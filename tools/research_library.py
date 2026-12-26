"""Read-only, offline checks and lookup for docs/research. Never fetch a reference."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from graphlib import CycleError, TopologicalSorter
import json
import os
from pathlib import Path
import posixpath
import re
import sys
from unicodedata import normalize
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from tools.coordination import regular, source_path
from tools.impact import key

BASE = 'docs/research'
INDEX = '研究总索引.md'
GUIDE = '使用说明与模板.md'
FIELDS = ('来源', '记录', '要点', '适用', '状态', '关联')
STATES = ('已采用', '部分采用', '待验证', '暂缓', '放弃')
HEADING = re.compile(r'## ([A-Z]+)-([0-9]{3})[ \t]+(\S.*)')
REFERENCE = re.compile(r'(?<![A-Za-z0-9_-])([A-Z]+-[0-9]{3})(?![A-Za-z0-9_-])')
LINK = re.compile(r'\[[^\]\n]+\]\((<[^>\n]+>|(?:[^()<>\n]|\([^()\n]*\))+)\)')


def fold(text):
    return normalize('NFKC', text).casefold()


def target(link, document):
    """Return a comparison key and an optional local path, without resolving the filesystem."""
    url = link.strip().removeprefix('<').removesuffix('>')
    if not url or '\\' in url or not url.isprintable():
        raise ValueError('链接为空或含非法字符')
    parts = urlsplit(url)
    if parts.scheme in ('http', 'https'):
        if not parts.hostname or parts.username is not None or any(c.isspace() for c in url):
            raise ValueError('网址不完整或含凭据、空格')
        host = parts.hostname.lower()
        if parts.port is not None and parts.port != {'http': 80, 'https': 443}[parts.scheme]:
            host += f':{parts.port}'
        path = parts.path.rstrip('/')
        # A numeric post ID survives handle changes, domain aliases and share parameters.
        if host in {'x.com', 'www.x.com', 'mobile.x.com',
                    'twitter.com', 'www.twitter.com', 'mobile.twitter.com'}:
            post = re.fullmatch(r'/(?:[A-Za-z0-9_]{1,15}|i/web)/status/([0-9]+)', path)
            if post:
                return 'https://x.com/i/status/' + post[1], None
        if host == 'github.com':
            repo = re.fullmatch(r'/([^/]+)/([^/]+)', path)
            if repo:
                path = path.lower().removesuffix('.git')
        query = '&'.join(p for p in parts.query.split('&')
                         if not p.lower().startswith(('utm_', 'fbclid=', 'gclid=')))
        return f'{parts.scheme}://{host}{path}' + ('?' + query if query else ''), None
    if parts.scheme or parts.netloc:
        raise ValueError('仅支持网页和项目内相对链接')
    path = unquote(parts.path)
    if path.startswith('/'):
        raise ValueError('项目内请用相对路径')
    if not path and not parts.fragment:
        raise ValueError('本地链接缺少目标')
    path = posixpath.normpath(posixpath.join(posixpath.dirname(document), path)) if path else document
    return key(path) + ('#' + unquote(parts.fragment) if parts.fragment else ''), path


@dataclass
class Entry:
    id: str
    title: str
    path: str
    line: int
    values: dict[str, str]
    gap: int = 0
    sources: set[str] = field(default_factory=set)
    origins: set[str] = field(default_factory=set)

    @property
    def status(self):
        return self.values['状态'].partition('·')[0].strip()

    @property
    def location(self):
        return f'{self.path}:{self.line}'

    def markdown(self):
        return '\n'.join([f'## {self.id} {self.title}'] +
                         [f'- **{label}** {value}' for label, value in self.values.items()])


@dataclass
class Library:
    entries: dict[str, Entry] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    pending: list[str] = field(default_factory=list)
    topics: dict[str, str] = field(default_factory=dict)
    duplicates: list[list[str]] = field(default_factory=list)

    def check_entry(self, root, entry):
        def error(offset, message):
            self.errors.append(f'{entry.path}:{entry.line + entry.gap + offset} {entry.id} {message}')

        record = entry.values['记录']
        stamp = re.fullmatch(r'([0-9]{4}-[0-9]{2}-[0-9]{2})\s*·\s*([^·]+)·\s*(.+)', record)
        try:
            if not stamp or not stamp[2].strip() or not stamp[3].strip(' ·'):
                raise ValueError
            date.fromisoformat(stamp[1])
        except ValueError:
            error(2, '记录应为有效日期 YYYY-MM-DD · 渠道 · 版本或范围')
        if entry.status not in STATES or not entry.values['状态'].partition('·')[2].strip():
            error(5, '状态词无效或缺少依据')

        for offset, (name, value) in enumerate(entry.values.items(), 1):
            links = LINK.findall(value)
            # Links may be labelled with an ID. Do not treat parts of a URL as IDs.
            visible = LINK.sub(lambda m: m[0].split('](')[0], value)
            if '](' in visible:
                error(offset, f'{name}含不完整的 Markdown 链接')
            refs = set(REFERENCE.findall(visible)) if name in ('来源', '关联') else set()
            if name in ('来源', '关联') and not links and not refs:
                error(offset, f'{name}应含链接或关联编号')
            for ref in sorted(refs):
                if ref == entry.id or ref not in self.entries:
                    error(offset, f'无效关联编号 {ref}')
                elif name == '来源':
                    entry.origins.add(ref)
            for n, link in enumerate(links, 1):
                try:
                    identity, local = target(link, entry.path)
                    if local is not None and not regular(source_path(root, local)):
                        raise ValueError('项目内目标不存在')
                    if name == '来源':
                        entry.sources.add(identity)
                except (ValueError, OSError) as exc:
                    error(offset, f'{name}第 {n} 个链接有误（{exc}）')

    def parse(self, text, path, prefix):
        lines = text.splitlines()
        if not lines or not re.fullmatch(r'# \S.*', lines[0]):
            self.errors.append(f'{path}:1 缺少一级专题标题')
        starts = [i for i, line in enumerate(lines) if line.startswith('##')]
        if not starts:
            self.errors.append(f'{path}:1 未找到条目')
        for start, end in zip(starts, starts[1:] + [len(lines)]):
            location = f'{path}:{start + 1}'
            match = HEADING.fullmatch(lines[start].rstrip())
            if not match:
                self.errors.append(f'{location} 应为 ## {prefix}-001 标题')
                continue
            number = f'{match[1]}-{match[2]}'
            if match[1] != prefix:
                self.errors.append(f'{location} 编号 {number} 不属于 {prefix}')
            if number in self.entries:
                self.errors.append(f'{location} 重复编号 {number}，已见 {self.entries[number].location}')
                continue
            # Markdown editors may separate the heading from its list by a blank line.
            gap = int(start + 1 < end and not lines[start + 1].strip())
            body = lines[start + 1 + gap:end]
            while body and not body[-1].strip():
                body.pop()
            if len(body) != len(FIELDS):
                self.errors.append(f'{location} {number} 标题后须恰好六行，实际 {len(body)} 行')
                continue
            values = {}
            for i, (label, line) in enumerate(zip(FIELDS, body), 1):
                marker = f'- **{label}** '
                if not line.startswith(marker) or not line[len(marker):].strip():
                    self.errors.append(f'{path}:{start + gap + i + 1} {number} 应为 {marker}内容')
                    break
                values[label] = line[len(marker):].strip()
            else:
                self.entries[number] = Entry(number, match[3], path, start + 1, values, gap)

    def load_topics(self, root, index):
        seen = set()
        for line_no, line in enumerate(index.splitlines(), 1):
            if not line.startswith('|') or line.startswith(('| 前缀 ', '|---')):
                continue
            cells = [c.strip() for c in line.strip('| ').split('|')]
            label = f'{BASE}/{INDEX}:{line_no}'
            if len(cells) != 4 or not re.fullmatch('[A-Z]+', cells[0]):
                self.errors.append(f'{label} 索引需要大写字母前缀和四列')
                continue
            prefix, cell, _, _ = cells
            link = LINK.fullmatch(cell)
            reserved = re.fullmatch(r'`([^`]+)`', cell)
            if not (link or reserved):
                self.errors.append(f'{label} 专题应为 Markdown 链接或预留路径')
                continue
            name = (link or reserved)[1]
            if (prefix in self.topics or key(name) in seen or name in (GUIDE, INDEX)
                    or not name.endswith('.md') or len(name.split('/')) > 2):
                self.errors.append(f'{label} 前缀或专题路径重复、无效')
                continue
            seen.add(key(name))
            self.topics[prefix] = name
            path = f'{BASE}/{name}'
            try:
                file = source_path(root, path)
                if not regular(file):
                    if reserved:
                        self.pending.append(prefix)
                        continue
                    raise ValueError('索引中的专题不存在')
                self.parse(file.read_text(encoding='utf-8-sig'), path, prefix)
            except (ValueError, OSError) as exc:
                self.errors.append(f'{label} {prefix} {exc}')
        if not self.topics:
            self.errors.append(f'{BASE}/{INDEX} 未登记专题')
        # Flag new topics without ever opening an unregistered file or descending into links.
        for folder, dirs, files in os.walk(root / BASE, onerror=lambda exc: self.errors.append(str(exc))):
            parent = Path(folder).relative_to(root)
            for directory in sorted(dirs):
                try:
                    if parent.as_posix() != BASE:
                        raise ValueError('专题只支持一层分类')
                    source_path(root, f'{parent.as_posix()}/{directory}/index.md')
                except ValueError as exc:
                    self.errors.append(f'{parent}/{directory} {exc}')
                    dirs.remove(directory)
            for file in sorted(files):
                name = (parent / file).relative_to(BASE).as_posix()
                if file.endswith('.md') and name not in (GUIDE, INDEX) and key(name) not in seen:
                    self.errors.append(f'{BASE}/{name} 专题未登记到总索引')

    @classmethod
    def read(cls, root):
        library = cls()
        index = source_path(root, f'{BASE}/{INDEX}')
        if not regular(index):
            raise ValueError('找不到研究总索引')
        library.load_topics(root, index.read_text(encoding='utf-8-sig'))
        sources = defaultdict(list)
        for entry in library.entries.values():
            library.check_entry(root, entry)
            for identity in sorted(entry.sources):
                sources[identity].append(entry.id)
        library.duplicates = [list(group) for group in dict.fromkeys(
            tuple(ids) for ids in sources.values() if len(ids) > 1)]
        # Resolve indirect sources for lookup only. Intentional references are not duplicates.
        graph = TopologicalSorter({e.id: e.origins for e in library.entries.values()})
        try:
            for number in graph.static_order():
                entry = library.entries[number]
                for ref in entry.origins:
                    entry.sources.update(library.entries[ref].sources)
        except CycleError as exc:
            library.errors.append('来源循环引用 ' + ' → '.join(exc.args[1]))
        return library


def main(argv=None, root=ROOT):
    parser = argparse.ArgumentParser(description='只读检索和校验研究知识库，不联网、不改文件')
    commands = parser.add_subparsers(dest='action', required=True)
    check = commands.add_parser('check', help='核对格式、编号、项目内链接与重复来源')
    check.add_argument('--duplicates', action='store_true', help='列出共享同一来源的编号')
    check.add_argument('--strict', action='store_true', help='将尚未到位的预留专题也算为错误')
    search = commands.add_parser('search', help='按编号、关键词、状态或来源查询')
    search.add_argument('words', nargs='*', help='多个关键词须同时命中')
    search.add_argument('--status', choices=STATES)
    search.add_argument('--prefix', help='只看该专题，例如 NAV')
    search.add_argument('--source', help='按网页链接查重，忽略跟踪参数')
    search.add_argument('--full', action='store_true', help='显示完整条目')
    search.add_argument('--limit', type=int, default=10)
    for command in (check, search):
        command.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    try:
        lib = Library.read(root)
        if args.action == 'search':
            if args.limit < 1:
                parser.error('--limit 需要正整数')
            if args.prefix and args.prefix.upper() not in lib.topics:
                parser.error('未登记的专题前缀')
            source = target(args.source, f'{BASE}/{INDEX}')[0] if args.source else None
    except (OSError, ValueError) as exc:
        print(f'无法核对研究库：{exc}', file=sys.stderr)
        return 2
    if args.action == 'check' and args.strict and lib.pending:
        lib.errors.append('预留专题尚未到位 ' + '、'.join(lib.pending))
    summary = dict(topics=len(lib.topics), entries=len(lib.entries), pending=lib.pending, errors=lib.errors)
    if not args.json:
        for error in lib.errors:
            print(error, file=sys.stderr)
    if args.action == 'check':
        if args.json:
            counts = Counter(e.id.partition('-')[0] for e in lib.entries.values())
            states = Counter(e.status for e in lib.entries.values())
            print(json.dumps(dict(summary, duplicates=lib.duplicates, by_status=states,
                                  by_prefix={p: counts[p] for p in lib.topics}), ensure_ascii=False))
        else:
            print(f'专题 {len(lib.topics)}，条目 {len(lib.entries)}，待补 {len(lib.pending)}，'
                  f'错误 {len(lib.errors)}，同源候选 {len(lib.duplicates)} 组')
            if lib.pending:
                print('预留 ' + '、'.join(lib.pending))
            if args.duplicates:
                for ids in lib.duplicates:
                    print('同源候选 ' + '、'.join(ids))
    else:
        words = [fold(word) for word in args.words]

        def rank(entry):
            if args.prefix and not entry.id.startswith(args.prefix.upper() + '-'):
                return 0
            if (args.status and args.status != entry.status) or (source and source not in entry.sources):
                return 0
            text = fold(entry.path + '\n' + entry.markdown())
            if not all(word in text for word in words):
                return 0
            return 1 + sum(3 if word == fold(entry.id) else int(word in fold(entry.title))
                           for word in words)

        matches = [(score, e) for e in lib.entries.values() if (score := rank(e))]
        matches.sort(key=lambda pair: -pair[0])
        page = [e for _, e in matches[:args.limit]]
        if args.json:
            items = [dict(id=e.id, title=e.title, path=e.path, line=e.line, status=e.status,
                          **({'fields': e.values} if args.full else {})) for e in page]
            print(json.dumps(dict(summary, total=len(matches), results=items), ensure_ascii=False))
        else:
            print(f'命中 {len(matches)} 条，显示 {len(page)} 条')
            for e in page:
                print(f'{e.id} [{e.status}] {e.title}  {e.location}')
                if args.full:
                    print(e.markdown())
    return int(bool(lib.errors))


if __name__ == '__main__':
    raise SystemExit(main())
