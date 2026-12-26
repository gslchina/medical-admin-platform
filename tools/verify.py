"""Identify the actual source under test and run a focused or complete offline check."""
import argparse
from hashlib import sha256
from importlib import metadata
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from scripts.check_build import test_environment
from tools import coordination
from tools.package_static import GUIDE_FILES, PORTABLE_REQUIRED


GROUPS = {
    'coordination': ('test_coordination', 'test_dev_check', 'test_verification'),
    'modules': ('test_module_integration', 'test_1c_migrations', 'test_backup_pool',
                'test_restore_identity', 'test_quality_scope'),
    'lifecycle': ('browser_workspace_lifecycle', 'browser_operation_safety', 'browser_1b_idle_session',
                  'browser_quality', 'browser_data_tools', 'browser_person_archive', 'browser_workbench_navigation'),
    'package': ('test_qc_packaging', 'test_phase2_package', 'test_packaging_inputs',
                'test_macos_build_environment', 'test_windows_build_environment', 'test_verification'),
}
FIXED = {'.gitignore', '.gitattributes', 'AGENTS.md', 'MASTER_SPEC.md', 'README.md', 'launcher.py',
         'requirements.txt', 'scripts/.gitattributes', 'scripts/requirements-build.txt',
         'tests/phase0_known_differences.json', 'qc_portal/jiangsu.json',
         '.github/workflows/windows-build.yml', *GUIDE_FILES,
         '启动医务工作台.command', '启动医务工作台-Mac.command', '试用医务科质控.command', '试用病历质控.command'}
EXTENSIONS = {
    'medical_admin': {'.py'}, 'qc_portal': {'.py'}, 'tools': {'.py'},
    'scripts': {'.py', '.js', '.ps1', '.sh'}, 'tests': {'.py', '.js'},
    'medical_admin/static': {'.js', '.css', '.html', '.png', '.txt'},
    'medical_admin/static/images': {'.png'}, 'qc_portal/static': {'.js', '.css', '.html'},
    'docs/phase0': {'.md', '.patch', '.json', '.png', '.py'}, 'docs/phase0/screenshots': {'.json', '.png'},
}


def allowed(name):
    path = PurePosixPath(name)
    if name in FIXED:
        return True
    if (path.name.startswith('.') or path.name in {'auth.json', 'local-config.json'} or
            path.name.endswith('.local.json') or '.sqlite' in path.name):
        return False
    return path.suffix in EXTENSIONS.get(str(path.parent), ())


def git(root, *args, data=None):
    env = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0')
    for key in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR'):
        env.pop(key, None)
    return subprocess.check_output(['git', '--no-optional-locks', '-c', 'core.fsmonitor=false', *args],
                                   input=data, cwd=root, env=env)


def paths(raw):
    return set(filter(None, raw.decode('utf-8').split('\0')))


def inventory(root, target=None):
    """Copy only selected source bytes, never a working tree, profile or result directory."""
    for folder in (*EXTENSIONS, '.git'):
        if (root / folder).is_symlink():
            raise ValueError(f'Linked source directory: {folder}')
    names = paths(git(root, 'ls-files', '-z', '--cached', '--others', '--exclude-standard',
                      '--', *sorted(FIXED), *EXTENSIONS))
    if git(root, 'ls-files', '-z', '--others', '--exclude-standard', '--', 'docs/phase0/'):
        raise ValueError('Unexpected untracked input in the protected baseline')
    files = {}
    for name in sorted(names):
        if not allowed(name):
            if name.startswith('medical_admin/'):
                raise ValueError(f'Unexpected application path: {name}')
            continue
        source = root / name
        if source.is_symlink() or source.resolve() != source:
            raise ValueError(f'Linked source input: {name}')
        if not source.exists():  # Preserve unstaged deletion in the isolated copy.
            continue
        if not source.is_file():
            raise ValueError(f'Expected regular source file: {name}')
        content = source.read_bytes()
        files[name] = sha256(content).hexdigest()
        if target is not None:
            output = target / name
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open('xb') as stream:
                stream.write(content)
            output.chmod(source.stat().st_mode & 0o777)
    return files


def version(root, target=None):
    files = inventory(root, target)
    tracked = paths(git(root, 'ls-tree', '--name-only', '-rz', 'HEAD', '--',
                        'medical_admin/', *PORTABLE_REQUIRED))
    runtime = set(PORTABLE_REQUIRED)
    runtime.update(n for n in tracked | files.keys()
                   if n.startswith('medical_admin/') and n.count('/') == 1 and n.endswith('.py'))
    changed = paths(git(root, 'diff', '--no-renames', '--name-only', '-z', 'HEAD', '--', *sorted(runtime)))
    return dict(head=git(root, 'rev-parse', 'HEAD').decode().strip(),
                index=sha256(git(root, 'ls-files', '--stage', '-z')).hexdigest(),
                digest=sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(),
                delivery_changes=sorted(changed | (runtime - tracked) | (runtime - files.keys())), files=files)


def snapshot(root, target):
    """Reproduce HEAD and index separately, including staged edits with further working changes."""
    target.mkdir(exist_ok=False)
    if git(root, 'ls-files', '-u', '-z'):
        raise ValueError('Resolve index conflicts before verification')
    git(root, 'clone', '--quiet', '--no-checkout', '--local', '--shared', '--template=', str(root), str(target))
    conversion = git(root, 'config', '--get', '--default', 'false', 'core.autocrlf').decode().strip()
    git(target, 'config', '--local', 'core.autocrlf', conversion)
    index = git(root, 'ls-files', '--stage', '-z')
    git(target, 'update-index', '-z', '--index-info', data=index)
    info = version(root, target)
    if (git(target, 'ls-files', '--stage', '-z') != index or version(target) != info or
            git(root, 'ls-files', '--stage', '-z') != index or version(root) != info):
        raise ValueError('Source, index or HEAD changed during verification setup')
    return info


def commands(group):
    python = [sys.executable, '-B']
    if group == 'all':
        return [python + ['tools/run_phase0.py', '--suite', 'all'],
                ['node', '--test', 'tests/qc_suggest.test.js'],
                python + ['tests/browser_qc_portal.py', '--channel', 'chrome']]
    return [python + ['-m', 'unittest', '-v', *GROUPS[group]]]


def signature(info, plan):
    """Use the same inventory as snapshot(). No environment values are persisted."""
    environment = [sys.version, platform.system(), platform.release(), platform.machine(),
                   os.environ.get('PYTHONPATH'), os.environ.get('TZ')]
    for package in ('openpyxl', 'et-xmlfile', 'cryptography', 'pypdfium2', 'Pillow', 'playwright'):
        try:
            environment.append(metadata.version(package))
        except metadata.PackageNotFoundError:
            environment.append(None)
    chrome = test_environment(browser=False, history=False).get('CHROMIUM_PATH')
    for file in (sys.executable, shutil.which('node'), shutil.which('git'), chrome):
        if file and Path(file).is_file():
            stat = Path(file).stat()
            environment.append([file, stat.st_size, stat.st_mtime_ns])
        else:
            environment.append(None)
    return dict(head=info['head'], index=info['index'], digest=info['digest'],
                commands=sha256(json.dumps(plan).encode('utf-8')).hexdigest(),
                environment=sha256(json.dumps(environment).encode('utf-8')).hexdigest())


def proof(folder, group):
    """Verify exactly the expected output files. Do not accept paths supplied by a log."""
    required = ['inputs.json', 'results.json', *(f'logs/{n+1}.log' for n in range(len(commands(group))))]
    if group == 'all':
        required.append('source/tools/.cache/phase0/RESULTS-all.json')
    values = {}
    for name in required:
        path = folder / name
        if path.resolve() != path or not coordination.regular(path) or not path.stat().st_size:
            raise ValueError('验证证据缺失、为空或使用链接')
        values[name] = sha256(path.read_bytes()).hexdigest()
    return values


def compare(board, group, current):
    last = board.last_check(group)
    if not last:
        return dict(match=False, reason='本机尚无该组的协作验证记录')
    result = dict(match=False, task=last['task'], group=group, folder=last['folder'], number=last['number'])
    if 'statuses' not in last:
        return dict(result, running=True, reason='已有验证登记在运行，请核对进程和原始结果')
    if last['statuses'] != [0] * len(commands(group)):
        return dict(result, reason='上次验证失败或中断，先查原始结果')
    changed = [k for k in current if last['signature'].get(k) != current[k]]
    if changed:
        return dict(result, reason='需要重新核对 ' + '、'.join(changed))
    if not re.fullmatch(r'medical-verify-[A-Za-z0-9_-]+', last['folder']):
        raise ValueError('验证目录标识无效')
    folder = Path(tempfile.gettempdir()).resolve() / last['folder']
    try:
        if proof(folder, group) != last['proof']:
            return dict(result, reason='原始验证记录有改动')
    except (OSError, ValueError) as error:
        return dict(result, reason=f'无法核对上次验证：{error}')
    return dict(result, match=True, folder=str(folder), reason='同版同组结果可供核对，仍须检查实际覆盖及跳过项')


def check_group(board, group, info):
    """Full-suite coverage is a lead, never a substitute for a group result."""
    current = signature(info, commands(group))
    result = compare(board, group, current)
    if group == 'all' or result['match'] or result.get('running'):
        return result
    full = compare(board, 'all', signature(info, commands('all')))
    if not full['match'] or full['number'] < result.get('number', 0):
        return result
    report = Path(full['folder']) / 'source/tools/.cache/phase0/RESULTS-all.json'
    data = json.loads(report.read_text(encoding='utf-8'))
    covered = dict.fromkeys(GROUPS[group], 0)
    for bucket in ('test_*.py', 'browser*.py'):
        row = data.get(bucket, {})
        omitted = {name for k in ('skipped', 'failures', 'errors') for name, _ in row.get(k, [])}
        omitted.update(row.get('expectedFailures', ()))
        omitted.update(row.get('unexpectedSuccesses', ()))
        bad = {name.split('.')[0] for name in omitted}
        for name in set(row.get('executed', ())):
            module = name.split('.')[0]
            if module in covered and module not in bad:
                covered[module] += 1
    if all(covered.values()):
        result.update(coverage=covered, full_report=str(report))
    return result


def execute(plan, source, output, env):
    output.mkdir(exist_ok=False)
    statuses = []
    for number, command in enumerate(plan, 1):
        path = output / f'{number}.log'
        with path.open('xb') as log:
            try:
                code = subprocess.run(command, cwd=source, env=env, stdout=log, stderr=subprocess.STDOUT).returncode
            except OSError as error:
                log.write(str(error).encode('utf-8'))
                code = 2
        statuses.append(code)
        print(f'[{code}] {path}', flush=True)
    return statuses


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('group', choices=['version', *GROUPS, 'all'])
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument('--list', action='store_true', help='Show commands without running or copying')
    actions.add_argument('--task', help='在已认领任务下运行并登记同版验证')
    actions.add_argument('--check', action='store_true', help='只核对最近一次已登记结果，不运行测试')
    parser.add_argument('--owner', help='同协作台账，仅用于无会话标识的 --task')
    parser.add_argument('--json', action='store_true', help='Structured version or comparison report')
    args = parser.parse_args()
    if (args.json and args.group != 'version' and not args.check
            or args.group == 'version' and (args.list or args.task or args.check)
            or args.owner and not args.task):
        parser.error('Use --json with version or --check, --owner with --task, and group options only with groups.')
    if args.group == 'version':
        info = version(ROOT)
        if args.json:
            print(json.dumps(info, ensure_ascii=False, indent=2))
        else:
            print(f"HEAD {info['head']}\n{len(info['files'])} 个验收文件  SHA-256 {info['digest']}")
            print(f"便携版交付输入与 HEAD 不一致的有 {len(info['delivery_changes'])} 个")
            for name in info['delivery_changes']:
                print('  ' + name)
        return int(bool(info['delivery_changes']))
    plan = commands(args.group)
    if args.list:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return 0
    if args.check:
        result = check_group(coordination.Board(ROOT), args.group, version(ROOT))
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else
              '  '.join(filter(None, [result['reason'], result.get('task'), result.get('folder')])))
        if not args.json and 'coverage' in result:
            print('同版全量含本组各模块，先核对用例以免重复运行  ' + result['full_report'])
        return int(not result['match'])
    if args.task:
        board = coordination.Board(ROOT)
        board.guard(args.task, [], args.owner)
    env = test_environment(browser=args.group in ('all', 'lifecycle'), history=args.group == 'all')
    folder = Path(tempfile.mkdtemp(prefix='medical-verify-')).resolve()
    print(f'{args.group}  {folder}', flush=True)
    source = folder / 'source'
    info = snapshot(ROOT, source)
    print(f"{info['head']}  {info['digest']}  {len(info['files'])} inputs", flush=True)
    with (folder / 'inputs.json').open('x', encoding='utf-8') as stream:
        json.dump(info, stream, ensure_ascii=False, indent=2)
    extra = [p for p in env.get('PYTHONPATH', '').split(os.pathsep)
             if p and not Path(p).resolve().is_relative_to(ROOT)]
    env.update(PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8', TMPDIR=str(folder),
               TMP=str(folder), TEMP=str(folder), DEPARTMENT_SCREENSHOTS='optional-departments',
               PYTHONPATH=os.pathsep.join([str(source), str(source / 'tests'), str(source / 'tools'), *extra]))
    statuses, evidence = [], None
    if args.task:
        initial = signature(info, plan)
        number = board.begin_check(args.task, args.owner, args.group, initial, folder.name)
    try:
        statuses = execute(plan, source, folder / 'logs', env)
        with (folder / 'results.json').open('x', encoding='utf-8') as stream:
            json.dump(dict(commands=plan, statuses=statuses, digest=info['digest']), stream, ensure_ascii=False, indent=2)
        if args.task and not any(statuses):
            evidence = proof(folder, args.group)
    finally:
        if args.task:
            board.end_check(number, statuses, evidence)
    if args.task and not any(statuses) and initial != signature(version(ROOT), plan):
        print('送测副本通过，当前工作区或环境已变化，需对照本次 inputs.json 重新核对影响。', file=sys.stderr)
        return 1
    return int(any(statuses))


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except coordination.Conflict as error:
        print(error, file=sys.stderr)
        raise SystemExit(1)
    except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        raise SystemExit(2)
