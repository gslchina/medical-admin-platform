"""本仓库的本机开发台账。只写 Git 公共目录中的协作元数据，不改源码和 Git 索引。"""
from __future__ import annotations

import argparse
from contextlib import contextmanager, closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from tools.impact import CONTRACTS, impact, key


class Conflict(ValueError):
    """The caller can still work on unrelated scope."""


def identifier(value):
    if not value or not re.fullmatch(r'[\w-]{1,64}', value):
        raise ValueError('任务、决定或本地代号须为 1–64 个字母、汉字、数字、下划线或短横线')
    return key(value)


def brief(value):
    if not value or not value.strip() or len(value) > 400 or not value.isprintable():
        raise ValueError('请提供 1–400 字的单行开发摘要，不含真实资料、对话或凭据')
    return value.strip()


def digest(value):
    return sha256(value.encode('utf-8')).hexdigest()[:16]


def identity(owner=None):
    for variable in ('T3CODE_THREAD_ID', 'CODEX_THREAD_ID'):
        if os.environ.get(variable):
            if owner:
                raise ValueError('已识别会话，不接受 --owner 覆盖')
            return 'session-' + digest(variable + ':' + os.environ[variable])
    if not owner:
        raise ValueError('未识别会话，请用 --owner 指定固定的本地代号')
    return 'local-' + identifier(owner)


def git(root, *args, optional=False):
    env = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0')
    for name in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR'):
        env.pop(name, None)
    proc = subprocess.run(['git', '--no-optional-locks', '-c', 'core.fsmonitor=false', *args],
                          cwd=root, capture_output=True, timeout=15, env=env, stdin=subprocess.DEVNULL)
    if optional and proc.returncode == 1:
        return ''
    proc.check_returncode()
    return proc.stdout.decode('utf-8').rstrip('\n')


def regular(path):
    if path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction()):
        raise ValueError('协作路径禁止链接或联接点')
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError('协作范围仅接受普通文件，不接受目录或硬链接')
    return True


def source_path(root, name):
    """Check the lexical allowlist before probing any component. Never walk a source tree."""
    parts = key(name).split('/')
    if (not name.isprintable() or re.search(r'[\\:*?"<>|~]', name)
            or any(not p or p.endswith((' ', '.')) or p in ('data', 'backups', 'attachments', '__pycache__',
                     'auth.json', 'local-config.json') or '.sqlite' in p or p.endswith(('.local.json', '.db', '.log'))
                   or p.startswith('.') and p not in ('.agents', '.github', '.gitignore', '.gitattributes')
                   or re.fullmatch(r'(con|prn|aux|nul|com\d|lpt\d)(\..*)?', p) for p in parts)):
        raise ValueError('只接受项目内公开开发文件的相对路径')
    if len(parts) == 1:
        if parts[0] not in ('agents.md', 'master_spec.md', 'readme.md', 'launcher.py',
                            'requirements.txt', '.gitignore', '.gitattributes') and not name.endswith('.command'):
            raise ValueError('未知根文件')
    elif (parts[0] not in ('tools', 'tests', 'scripts', 'medical_admin', 'qc_portal', 'docs', '.agents', '.github')
          or Path(parts[-1]).suffix not in ('.py', '.js', '.css', '.html', '.md', '.txt', '.json',
                                             '.png', '.yaml', '.yml', '.sh', '.ps1', '.patch')):
        raise ValueError('不在开发文件范围内')
    path = root
    for part in name.split('/')[:-1]:
        path /= part
        if path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction()):
            raise ValueError('协作范围不跟随链接目录')
    return root / name


def fingerprint(root, names):
    files = {}
    for name in names:
        path = source_path(root, name)
        files[name] = sha256(path.read_bytes()).hexdigest() if regular(path) else None
    return files


def evidence(root, name, decision=False):
    if not (decision and name in ('MASTER_SPEC.md', 'AGENTS.md')
            or name and name.startswith('docs/') and name.endswith(('.md', '.json'))):
        raise ValueError('请提供项目规范或 docs/ 下的验收及决定记录')
    path = source_path(root, name)
    if not regular(path) or not path.stat().st_size:
        raise ValueError('未找到非空的记录文件')
    return name


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def conflicts(tasks, paths, interfaces, skip=None):
    requested = set(map(key, paths))
    result = []
    for task in tasks:
        if task['state'] != 'active' or task['id'] == skip:
            continue
        hits = [p for p in task['paths'] if key(p) in requested]
        shared = sorted(set(interfaces).intersection(task['interfaces']))
        if hits or shared:
            result.append(dict(id=task['id'], paths=hits, interfaces=shared))
    return result


def describe(hits):
    return ' / '.join(h['id'] + ' 占用 ' + '、'.join(h['paths'] + h['interfaces']) for h in hits)


def decisions(tasks):
    result = {}
    for task in tasks:
        for item in task['decisions']:
            old = result.get(item['key'])
            if not old or old['rev'] < item['rev']:
                result[item['key']] = item
    return result


class Board:
    """One append-only event stream per local Git repository, including linked worktrees."""
    def __init__(self, root=ROOT):
        self.root = root = root.resolve()
        dot = root / '.git'
        if dot.is_symlink() or not dot.exists():
            raise ValueError('项目没有可核对的 Git 目录')
        top, common, local = map(Path, git(root, 'rev-parse', '--path-format=absolute',
                                          '--show-toplevel', '--git-common-dir', '--git-dir').splitlines())
        if top != root or common.resolve() != common or common.name != '.git':
            raise ValueError('无法核对 Git 公共目录')
        if dot.is_dir():
            if local != dot or common != dot:
                raise ValueError('Git 工作目录不一致')
        elif (not regular(dot) or local.parent != common / 'worktrees' or local.resolve() != local
              or not regular(local / 'gitdir')
              or Path((local / 'gitdir').read_text(encoding='utf-8').strip()) != dot):
            raise ValueError('无法核对关联工作区')
        self.workspace = digest(str(root))
        self.file = common / 'workbench-coordination.sqlite3'

    @contextmanager
    def connect(self, write=False, create=False):
        exists = regular(self.file)
        for extension in ('-journal', '-wal', '-shm'):
            regular(Path(str(self.file) + extension))
        if not exists and not create:
            if write:
                raise Conflict('尚未认领任务')
            yield None
            return
        mode = 'rwc' if create else 'rw' if write else 'ro'
        with closing(sqlite3.connect(self.file.as_uri() + '?mode=' + mode, uri=True,
                                     isolation_level=None, timeout=8)) as db:
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version == 0 and create and not db.execute('SELECT 1 FROM sqlite_master').fetchone():
                db.execute('CREATE TABLE events(rev INTEGER PRIMARY KEY, task TEXT NOT NULL, body TEXT NOT NULL)')
                db.execute('CREATE INDEX by_task ON events(task, rev)')
                db.execute('CREATE TABLE checks(id INTEGER PRIMARY KEY, label TEXT NOT NULL, body TEXT NOT NULL)')
                db.execute('PRAGMA user_version=1')
            elif version != 1:
                raise ValueError('协作记录未就绪或版本不兼容，保留现场')
            yield db
            if write:
                db.commit()

    @staticmethod
    def latest(db):
        if db is None:
            return []
        return [dict(json.loads(body), rev=rev) for rev, body in db.execute(
            'SELECT rev, body FROM events WHERE rev IN (SELECT max(rev) FROM events GROUP BY task) '
            'ORDER BY rev DESC')]

    @staticmethod
    def owned(tasks, name, owner, workspace):
        task = next((t for t in tasks if t['id'] == name), None)
        if not task or task['state'] != 'active' or (task['owner'], task['workspace']) != (owner, workspace):
            raise Conflict('当前会话及工作区没有该任务的有效认领，请核对 status')
        return task

    def head(self):
        return git(self.root, 'rev-parse', '--verify', '--quiet', 'HEAD', optional=True)

    def review(self, task, paths=None):
        current = fingerprint(self.root, task['paths'] if paths is None else paths)
        head = self.head()
        changed = [name for name, value in current.items() if task['files'][name] != value]
        if task['head'] != head:
            changed.append('HEAD')
        if task['workspace'] != self.workspace:
            changed.append('工作区')
        token = digest(json.dumps([task['rev'], self.workspace, head, current], sort_keys=True))
        return dict(changed=changed, review=token, head=head, files=current)

    def status(self, name=None):
        with self.connect() as db:
            tasks = self.latest(db)
            running = [] if db is None else [
                dict(json.loads(body), number=number) for number, body in db.execute(
                    "SELECT id, body FROM checks WHERE label LIKE 'running:%' ORDER BY id")]
            if name:
                name = identifier(name)
                task = next((t for t in tasks if t['id'] == name), None)
                if not task:
                    raise Conflict('未找到任务')
                history = [dict(json.loads(body), rev=rev) for rev, body in db.execute(
                    'SELECT rev, body FROM events WHERE task=? ORDER BY rev', (name,))]
                checks = []
                for number, body in db.execute("SELECT id, body FROM checks WHERE label NOT LIKE 'running:%' ORDER BY id"):
                    run = json.loads(body)
                    if run['task'] == name:
                        checks.append(dict(number=number, group=run['group'], folder=run['folder'],
                                           ended=run['ended'], statuses=run['statuses'], digest=run['signature']['digest']))
                current = self.review(task)
                return dict(task=task, changed=current['changed'], review=current['review'], history=history, checks=checks,
                            running=[r for r in running if r['task'] == name])
            latest = list(decisions(tasks).values())
            for task in tasks:
                task.pop('files')
                task.pop('decisions')
            return dict(tasks=tasks, decisions=latest, workspace=self.workspace, running=running)

    def begin_check(self, name, owner, group, signature, folder):
        name = identifier(name)
        label = 'running:' + group
        with self.connect(write=True) as db:
            self.owned(self.latest(db), name, identity(owner), self.workspace)
            for number, body in db.execute('SELECT id, body FROM checks WHERE label=?', (label,)):
                prior = json.loads(body)
                if prior['signature'] == signature:
                    raise Conflict(f"同版 {group} 已在 {prior['task']} 登记运行 #{number}，先核对进程和结果")
            entry = dict(task=name, group=group, signature=signature, folder=folder, started=now())
            return db.execute('INSERT INTO checks(label,body) VALUES(?,?)', (label, json.dumps(entry))).lastrowid

    def end_check(self, number, statuses, proof):
        with self.connect(write=True) as db:
            row = db.execute("SELECT body FROM checks WHERE id=? AND label LIKE 'running:%'", (number,)).fetchone()
            if not row:
                raise Conflict('本次验证已交接或结束，保留原始结果，不再改写台账')
            entry = json.loads(row[0])
            entry.update(statuses=statuses, proof=proof, ended=now())
            db.execute('UPDATE checks SET label=?, body=? WHERE id=?',
                       (entry['group'], json.dumps(entry), number))

    def last_check(self, group):
        with self.connect() as db:
            if db is None:
                return None
            row = db.execute('SELECT id, body FROM checks WHERE label IN (?,?) ORDER BY id DESC LIMIT 1',
                             (group, 'running:' + group)).fetchone()
            return dict(json.loads(row[1]), number=row[0]) if row else None

    @staticmethod
    def interrupt_checks(db, name, stopped):
        for number, body in db.execute("SELECT id, body FROM checks WHERE label LIKE 'running:%'").fetchall():
            entry = json.loads(body)
            if entry['task'] == name:
                if not stopped:
                    raise Conflict('仍有登记运行的验证，先查进程和结果。已核实中断才用 pause --stopped')
                entry.update(statuses=[], proof=None, ended=now())
                db.execute('UPDATE checks SET label=?, body=? WHERE id=?', (entry['group'], json.dumps(entry), number))

    def plan(self, paths, interfaces=()):
        for path in paths:
            regular(source_path(self.root, path))
        info = impact(paths, interfaces)
        tasks = self.status()['tasks']
        hits = conflicts(tasks, paths, info['interfaces'])
        related = [t for t in tasks if t['state'] != 'active'
                   and (set(map(key, paths)).intersection(map(key, t['paths']))
                        or set(info['interfaces']).intersection(t['interfaces']))]
        return dict(paths=paths, conflicts=hits, related=related, **info)

    def guard(self, name, paths, owner):
        with self.connect() as db:
            task = self.owned(self.latest(db), identifier(name), identity(owner), self.workspace)
            for path in paths:
                regular(source_path(self.root, path))
                if path not in task['paths']:
                    raise Conflict('未认领 ' + path)
            return dict(id=task['id'], rev=task['rev'], paths=paths, changed=self.review(task, paths)['changed'])

    def change(self, args):
        action, name, owner = args.action, identifier(args.id), identity(args.owner)
        paths = getattr(args, 'paths', ())
        for path in paths:
            regular(source_path(self.root, path))
        if action == 'start':
            brief(args.goal)
        with self.connect(write=True, create=action == 'start') as db:
            tasks = self.latest(db)
            task = next((t for t in tasks if t['id'] == name), None)
            if action == 'start':
                if task:
                    raise Conflict('同名任务已有记录，请核对原任务和结果')
                for prior in tasks:
                    if prior['state'] != 'done' and key(prior['goal']).split() == key(args.goal).split():
                        raise Conflict(f"已有同一目标 {prior['id']}，请核对原任务")
                task = dict(id=name, goal=brief(args.goal), paths=[], interfaces=[], state='active',
                            note='已认领', decisions=[])
            elif action in ('resume', 'takeover'):
                required = 'paused' if action == 'resume' else 'active'
                if not task or task['state'] != required or task['rev'] != args.at:
                    raise Conflict('任务状态或版本已变化，请重新核对 status')
                current = self.review(task)
                if (current['changed'] or args.reviewed) and args.reviewed != current['review']:
                    raise Conflict('交接后有变化，重新核对 status 中的 review：' + '、'.join(current['changed']))
                if action == 'takeover':
                    task['reason'] = brief(args.reason)
                task['state'] = 'active'
            else:
                task = self.owned(tasks, name, owner, self.workspace)
                if action in ('checkpoint', 'pause', 'finish'):
                    task['note'] = brief(args.note)
                    if args.evidence:
                        task['evidence'] = evidence(self.root, args.evidence)
                    if action != 'checkpoint':
                        task['state'] = 'paused' if action == 'pause' else 'done'
            names = sorted(set(task['paths']).union(paths))
            if len(set(map(key, names))) != len(names):
                raise ValueError('认领中出现同一文件的不同拼写')
            interfaces = set(task['interfaces']).union(getattr(args, 'interface', ()))
            info = impact(names, interfaces)
            hits = conflicts(tasks, names, info['interfaces'], skip=name)
            if hits:
                raise Conflict(describe(hits) + '。未改变任何认领')
            if action in ('pause', 'takeover', 'finish'):
                self.interrupt_checks(db, name, action == 'takeover' or getattr(args, 'stopped', False))
            task.pop('rev', None)
            task.update(action=action, owner=owner, workspace=self.workspace, updated=now(), paths=names, **info)
            if action in ('resume', 'takeover'):
                task.update(head=current['head'], files=current['files'])
            elif action == 'extend':
                task['files'].update(fingerprint(self.root, set(names) - task['files'].keys()))
            elif action == 'decision':
                topic = identifier(args.key)
                prior = decisions(tasks).get(topic)
                if args.replaces != (prior['rev'] if prior else None):
                    raise Conflict('该决定已变化，请核对 status 后按最新 rev 使用 --replaces')
                decision = dict(key=topic, note=brief(args.note), state=args.state,
                                source=evidence(self.root, args.source, decision=True), task=name)
                decision['rev'] = db.execute('SELECT max(rev) + 1 FROM events').fetchone()[0]
                task['decisions'] = [d for d in task['decisions'] if d['key'] != decision['key']] + [decision]
            else:
                task.update(head=self.head(), files=fingerprint(self.root, names))
            task['rev'] = db.execute('INSERT INTO events(task,body) VALUES(?,?)',
                                     (name, json.dumps(task, ensure_ascii=False))).lastrowid
            return task


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest='action', required=True)
    for action, title in (
        ('status', '只读查看任务、决定或一项任务的版本和交接历史'),
        ('plan', '只读检查拟改路径、共享接口与建议验证组'),
        ('guard', '写入前核对当前会话、工作区和文件归属'),
        ('start', '原子认领任务与文件'), ('extend', '为已有认领追加文件'),
        ('checkpoint', '记录进度与下一步'), ('decision', '索引已有决定及依据'),
        ('pause', '交接并释放范围'), ('resume', '按版本接续已交接的任务'),
        ('takeover', '核实原任务停止后按版本接管'), ('finish', '记录本次结果并释放范围'),
    ):
        sub = subs.add_parser(action, help=title, description=title)
        sub.add_argument('--json', action='store_true')
        sub.add_argument('--owner', help='仅无会话标识时使用的本地代号')
        if action != 'plan':
            sub.add_argument('id', nargs='?' if action == 'status' else None, help='稳定的任务名')
        if action in ('start', 'extend', 'plan', 'guard'):
            sub.add_argument('paths', nargs='+', help='项目相对文件路径')
        if action in ('start', 'extend', 'plan'):
            sub.add_argument('--interface', action='append', choices=sorted(CONTRACTS), default=[])
        if action == 'start':
            sub.add_argument('--goal', required=True)
        if action in ('checkpoint', 'pause', 'finish', 'decision'):
            sub.add_argument('--note', required=True)
            if action != 'decision':
                sub.add_argument('--evidence', required=action == 'finish')
        if action == 'decision':
            sub.add_argument('key', help='同一决定沿用稳定名称')
            sub.add_argument('--state', choices=('confirmed', 'deferred', 'rejected'), required=True)
            sub.add_argument('--source', required=True)
            sub.add_argument('--replaces', type=int, help='更改同一决定时，指定上一条决定的 rev')
        if action == 'pause':
            sub.add_argument('--stopped', action='store_true', help='已核实登记中的验证进程全部停止')
        if action in ('resume', 'takeover'):
            sub.add_argument('--at', required=True, type=int, help='刚核对过的 rev')
            sub.add_argument('--reviewed', help='核对文件、版本或工作区变化后，填写 status 显示的 review 值')
            if action == 'takeover':
                sub.add_argument('--reason', required=True, help='原会话已停止的核实依据')
    return cli


def show_task(task):
    print(f"{task['id']}  r{task['rev']}  {task['state']}  {task['goal']}  {task['updated']}")
    print(f"  {task['owner']}  {task['workspace']}  {task['note']}")
    print('  范围  ' + '  '.join(task['paths']))
    if task['interfaces']:
        print('  接口  ' + '  '.join(task['interfaces']))
    if task.get('evidence'):
        print('  证据  ' + task['evidence'])


def show(result):
    if 'tasks' in result:
        for task in result['tasks']:
            show_task(task)
        if not result['tasks']:
            print('尚无协作记录。仍须核对进程和现有改动。')
    elif 'history' in result:
        show_task(result['task'])
        for entry in result['history']:
            print(f"  r{entry['rev']}  {entry['action']}  {entry['updated']}  {entry['note']}")
        for check in result['checks']:
            print(f"  验证 #{check['number']}  {check['group']}  {check['statuses'] or '中断'}"
                  f"  {check['digest'][:12]}  {check['folder']}")
    elif 'goal' in result:
        show_task(result)
    elif 'id' in result:
        print(f"{result['id']}  r{result['rev']}  已认领  " + '  '.join(result['paths']))
    for task in result.get('related', [])[:5]:
        print(f"  可追溯  {task['id']}  {task['state']}  {task['note']}  {task.get('evidence', '')}")
    for decision in result.get('decisions', []):
        print(f"{decision['key']}  r{decision['rev']}  {decision['state']}  {decision['note']}  {decision['source']}")
    for run in result.get('running', []):
        print(f"  待核对进程  #{run['number']}  {run['task']}  {run['group']}  {run['started']}  {run['folder']}")
    if result.get('conflicts'):
        print('! ' + describe(result['conflicts']))
    if result.get('areas'):
        print('影响  ' + '、'.join(result['areas']) + '    建议核对  ' + '  '.join(result['groups']))
    if result.get('changed'):
        print('! 与上次记录不同  ' + '  '.join(result['changed']))
        if 'review' in result:
            print('  review  ' + result['review'])


def main():
    args = parser().parse_args()
    try:
        board = Board()
        if args.action == 'status':
            result = board.status(args.id)
        elif args.action == 'plan':
            result = board.plan(args.paths, args.interface)
        elif args.action == 'guard':
            result = board.guard(args.id, args.paths, args.owner)
        else:
            result = board.change(args)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            show(result)
        return int(bool(result.get('conflicts') or args.action == 'guard' and result.get('changed')))
    except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
        if args.json:
            print(json.dumps({'error': str(exc)}, ensure_ascii=False))
        else:
            print(f'! {exc}', file=sys.stderr)
        return 1 if isinstance(exc, Conflict) else 2


if __name__ == '__main__':
    raise SystemExit(main())
