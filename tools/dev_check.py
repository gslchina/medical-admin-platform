"""开发前只读检查。只提供线索，不运行应用、测试或正式保护逻辑。"""
from __future__ import annotations

import argparse
import ast
from html.parser import HTMLParser
from importlib import metadata
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from tools import coordination
from tools.impact import impact


RUNNER = 'tools/run_phase0.py'
SIDEBAR = 'medical_admin/static/index.html'
EXPECTATIONS = {
    'tests/browser_workflow.py': 'WorkflowBrowser.A3_LINKS',
    'tests/browser_workbench_navigation.py': 'LINKS',
}
PATHS = ('medical_admin/', 'qc_portal/', 'tests/', 'tools/', 'scripts/', 'docs/',
         'AGENTS.md', 'README.md', 'MASTER_SPEC.md', 'launcher.py', 'requirements.txt',
         ':(top,glob)*.command', '.gitignore', '.gitattributes')
EXCLUDE = ('data/**', 'attachments/**', 'backups/**', '.cache/**', '__pycache__/**',
           '.env*', 'auth.json', '.auth-*', 'local-config.json', '*.local.json',
           '*.sqlite*', '*.db', '*.db-*', '*.log')


def source(name):
    path = ROOT
    for part in PurePosixPath(name).parts:
        path = path / part
        if path.is_symlink():
            raise ValueError('跳过软链接')
    if not path.is_file():
        raise ValueError('缺少普通文件')
    return path.read_text(encoding='utf-8-sig')


def git(*args, optional=False):
    if (ROOT / '.git').is_symlink() or not (ROOT / '.git').exists():
        raise ValueError('项目根目录没有可用的 .git')
    command = ['git', '--no-optional-locks', '-c', 'core.fsmonitor=false', *args]
    env = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0')
    for name in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR'):
        env.pop(name, None)
    proc = subprocess.run(command, cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True,
                          env=env, timeout=15)
    if optional and proc.returncode == 1:
        return ''
    proc.check_returncode()
    return proc.stdout.decode('utf-8').rstrip('\n')


def check_git(report, runner):
    head = git('rev-parse', '--verify', '--quiet', 'HEAD', optional=True)
    tag = git('rev-parse', '--verify', '--quiet', 'refs/tags/baseline-before-overhaul^{commit}', optional=True)
    shallow = git('rev-parse', '--is-shallow-repository') == 'true'
    report['history'] = dict(head=head, baseline=bool(tag), shallow=shallow)
    if not head or not tag or shallow:
        report['problems'].append('核对 HEAD、baseline-before-overhaul 标签及完整历史后再做保护验收')

    excluded = [':(exclude,glob,icase)**/' + pattern for pattern in EXCLUDE]
    status = git('status', '--porcelain=v1', '-z', '--no-renames', '--untracked-files=all',
                 '--ignore-submodules=all', '--', *PATHS, *excluded)
    changes = report['changes']
    for item in filter(None, status.split('\0')):
        index, work, name = item[0], item[1], item[3:]
        if index == '?':
            changes['untracked'].append(name)
        else:
            if index != ' ':
                changes['staged'].append(name)
            if work != ' ':
                changes['modified'].append(name)
        if index + work in ('DD', 'AU', 'UD', 'UA', 'DU', 'AA', 'UU'):
            report['problems'].append('先核对合并冲突 ' + name)

    review = {RUNNER, 'tools/check_phase0.py'}
    if tag:
        review.update(git('ls-tree', '-r', '--name-only', '-z', tag, '--', 'tests/').split('\0'))
    if runner:
        # Later reviews also lock tests added after the original tag.
        for statement in runner.body:
            if isinstance(statement, ast.Assign):
                review.update(node.value for node in ast.walk(statement.value)
                              if isinstance(node, ast.Constant) and isinstance(node.value, str)
                              and node.value.startswith('tests/'))
    paths = set().union(*changes.values())
    report['review_paths'] = sorted(p for p in paths if p in review or p.startswith('docs/phase0/'))
    if report['review_paths']:
        report['problems'].append('涉及运行器、基线或保护检查列出的测试，按 AGENTS.md 第 2 节核对已有授权')


def assignment(tree, name):
    if '.' in name:
        cls, name = name.split('.')
        tree, = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls]
    value, = [n.value for n in tree.body if isinstance(n, ast.Assign)
              and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
    return value


def source_set(tree, expr, stack=()):
    """只接受集合字面量、已有常量和并集。不能解释时交给人工核对。"""
    if isinstance(expr, ast.Name) and expr.id not in stack:
        return source_set(tree, assignment(tree, expr.id), stack + (expr.id,))
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.BitOr):
        return source_set(tree, expr.left, stack) | source_set(tree, expr.right, stack)
    if isinstance(expr, ast.Set):
        paths = ast.literal_eval(expr)
        if all(isinstance(p, str) for p in paths):
            return paths
    raise ValueError('不能静态解析源码范围')


def check_scope(report, tree):
    if any(isinstance(n, ast.Name) and n.id == 'QUALITY_BASE' for n in ast.walk(tree)):
        base = ast.literal_eval(assignment(tree, 'QUALITY_BASE'))
        head = report['history'].get('head')
        if not head or not isinstance(base, str) or not re.fullmatch('[0-9a-f]{40}', base):
            raise ValueError('无法确认 QUALITY_BASE 生效点或 HEAD')
        try:
            ancestor = git('merge-base', base, head, optional=True)
        except subprocess.CalledProcessError as exc:
            raise ValueError('无法核对 QUALITY_BASE，请检查本地 Git 历史') from exc
        if ancestor != base:
            raise ValueError('当前分支未包含 QUALITY_BASE，不能套用最新源码许可')
    allowed = source_set(tree, assignment(tree, 'INTEGRATED_SOURCE'))
    candidates = set(report['planned']).union(*report['changes'].values())
    outside = sorted(p for p in candidates - allowed if p.startswith('medical_admin/'))
    report['outside_scope'] = outside
    if outside:
        report['problems'].append(f'{len(outside)} 个路径超出 INTEGRATED_SOURCE，暂存或提交前须核对保护范围')


class Sidebar(HTMLParser):
    def __init__(self):
        super().__init__()
        self.inside = False
        self.href = None
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == 'nav' and dict(attrs).get('id') == 'nav':
            if self.inside or self.links:
                raise ValueError('重复主导航')
            self.inside = True
        if self.inside and tag == 'a':
            self.href = dict(attrs).get('href', '')
            self.text = []

    def handle_data(self, data):
        if self.href is not None:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == 'nav':
            self.inside = False
        if tag == 'a' and self.href is not None:
            label = ' '.join(''.join(self.text).split())
            if not label or not self.href.startswith('#') or len(self.href) < 2:
                raise ValueError('主导航名称或路由无效')
            self.links.append((label, self.href[1:]))
            self.href = None


def read_sidebar():
    menu = Sidebar()
    menu.feed(source(SIDEBAR))
    menu.close()
    if not menu.links or menu.inside or menu.href is not None:
        raise ValueError('主导航缺失或标签未闭合')
    return menu.links


def check_navigation(report, links, path, name):
    expected = ast.literal_eval(assignment(ast.parse(source(path)), name))
    if not isinstance(expected, (list, tuple)) or not all(
            isinstance(pair, (list, tuple)) and len(pair) == 2 and all(isinstance(s, str) for s in pair)
            for pair in expected):
        raise ValueError('导航预期格式已变化')
    navigation = report['navigation']
    navigation['counts'][path] = len(expected)
    if links != [tuple(pair) for pair in expected]:
        navigation['different'].append(path)
        report['problems'].append(f'{path} 预期 {len(expected)} 项，侧栏 {len(links)} 项，核对名称、路由与顺序')


def supplemental_tests(tree):
    """列出运行器没有直接点名的 Node 文件及独立浏览器脚本候选。"""
    named = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    folder = ROOT / 'tests'
    if folder.is_symlink():
        raise ValueError('跳过测试目录软链接')
    candidates = []
    for path in [*folder.glob('*.test.js'), *folder.glob('browser*.py')]:
        name = path.relative_to(ROOT).as_posix()
        if name in named or path.name in named:
            continue
        if path.suffix == '.py':
            nodes = ast.parse(source(name), filename=name).body
            if not any(isinstance(n, ast.FunctionDef) and n.name == 'main' for n in nodes):
                continue
            if any(isinstance(n, ast.ClassDef) and n.bases for n in nodes):
                continue
        candidates.append(name)
    return sorted(candidates)


def check_environment(report):
    problems = report['problems']
    pins = {}
    for line in source('requirements.txt').splitlines():
        pin = line.partition('#')[0].strip()
        if not pin:
            continue
        if not re.fullmatch(r'[\w.-]+==[\w.+-]+', pin):
            raise ValueError('出现不能解析的依赖声明')
        name, expected = pin.split('==')
        try:
            pins[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            pins[name] = None
        if pins[name] != expected:
            problems.append(f'{pin}，当前 {pins[name] or "未安装"}')
    try:
        from playwright.sync_api import sync_playwright
        playwright = callable(sync_playwright)
    except (ImportError, OSError):
        playwright = False
    node = shutil.which('node') is not None
    chrome = os.environ.get('CHROMIUM_PATH', r'C:\Program Files\Google\Chrome\Application\chrome.exe')
    browser = Path(chrome).is_file() and os.access(chrome, os.X_OK)
    report['environment'] = dict(python=sys.version.split()[0], packages=pins,
                                 playwright=playwright, node=node, chromium=browser)
    if not playwright:
        problems.append('当前 Python 无法导入 sync_playwright，核对验收环境')
    if not node:
        problems.append('找不到 Node，核对 PATH')
    if not browser:
        problems.append('核对 CHROMIUM_PATH 指向的浏览器可执行文件')


def check_coordination(report):
    data = coordination.Board(ROOT).status()
    planned = report['planned']
    data['impact'] = impact(planned)
    data['conflicts'] = coordination.conflicts(data['tasks'], planned, data['impact']['interfaces'])
    if data['conflicts']:
        report['problems'].append('核对已有认领：' + coordination.describe(data['conflicts']))
    return data


def inspect(planned):
    report = dict(history={}, changes=dict(staged=[], modified=[], untracked=[]),
                  planned=[], outside_scope=[], review_paths=[],
                  navigation=dict(sidebar=None, counts={}, different=[]),
                  environment={}, supplemental=[], problems=[], errors=[])

    def check(label, function, *args):
        try:
            return function(*args)
        except (OSError, ValueError, TypeError, SyntaxError, sqlite3.Error, subprocess.SubprocessError) as exc:
            report['errors'].append(f'{label} 检查未完成，{exc}')

    for name in sorted(set(planned)):
        if (not name.startswith('medical_admin/') or '\\' in name or ':' in name
                or any(part in ('', '.', '..') for part in name.split('/'))):
            report['errors'].append('--plan 只接受 medical_admin/ 下的项目相对文件路径')
        else:
            report['planned'].append(name)
    runner = check(RUNNER, lambda: ast.parse(source(RUNNER)))
    check('Git', check_git, report, runner)
    report['coordination'] = check('协作台账', check_coordination, report)
    if runner:
        check(RUNNER, check_scope, report, runner)
        report['supplemental'] = check('独立测试', supplemental_tests, runner) or []
    links = check(SIDEBAR, read_sidebar)
    if links:
        report['navigation']['sidebar'] = len(links)
        for path, name in EXPECTATIONS.items():
            check(path, check_navigation, report, links, path, name)
    check('requirements.txt 与验收环境', check_environment, report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', action='append', default=[], help='拟新增的 medical_admin/ 路径，可重复')
    parser.add_argument('--json', action='store_true', help='输出结构化结果和改动路径')
    args = parser.parse_args()
    report = inspect(args.plan)
    code = 2 if report['errors'] else 1 if report['problems'] else 0
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        changes = report['changes']
        head = report['history'].get('head', '')[:12] or '未知'
        print(f'开发预检  HEAD {head}  Python {sys.version.split()[0]}')
        print(f"开发路径  暂存 {len(changes['staged'])}  未暂存 {len(changes['modified'])}"
              f"  未跟踪 {len(changes['untracked'])}  计划 {len(report['planned'])}  详见 --json")
        board = report['coordination']
        if board is not None:
            tasks = board['tasks']
            print(f"开发协作  进行中 {sum(t['state'] == 'active' for t in tasks)}"
                  f"  待接续 {sum(t['state'] == 'paused' for t in tasks)}"
                  f"  已收尾 {sum(t['state'] == 'done' for t in tasks)}  详见 tools/coordination.py status")
            for task in tasks:
                if task['state'] != 'done':
                    print(f"  {task['id']}  {task['state']}  {task['goal']}  {task['note']}")
            for run in board['running']:
                print(f"  待核对进程  #{run['number']}  {run['task']}  {run['group']}  {run['started']}")
            for decision in board['decisions']:
                print(f"  {decision['state']}  {decision['note']}  {decision['source']}")
            if report['planned']:
                print('影响  ' + '、'.join(board['impact']['areas'])
                      + '    建议核对  ' + '  '.join(board['impact']['groups']))
        for message in report['errors'] + report['problems']:
            print('! ' + message)
        for name in report['outside_scope'] + report['review_paths']:
            print('  ' + name)
        if report['supplemental']:
            print('按改动核对独立测试  ' + '  '.join(report['supplemental']))
        print(('未发现预检问题', '有待处理项', '检查不完整')[code] + '。预检不代替正式验收或授权。')
    return code


if __name__ == '__main__':
    raise SystemExit(main())
