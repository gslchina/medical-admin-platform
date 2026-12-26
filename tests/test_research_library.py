"""Read only disposable Markdown fixtures. No site, user material or working library required."""
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import research_library as research


def entry(number='EX-001', title='资料采集', url='https://example.org/item?id=5',
          state='待验证', related='[核对](../../核对.md)'):
    return f"""## {number} {title}
- **来源** [参考]({url})
- **记录** 2026-12-25 · 合成资料 · 第一版
- **要点** 合并同源候选前逐项复核。
- **适用** 研究流程
- **状态** {state} · 仅测试
- **关联** {related}"""


class ResearchLibrary(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.base = self.root / 'docs/research'
        self.index = self.base / research.INDEX
        self.topic = self.base / '方案/资料.md'
        self.topic.parent.mkdir(parents=True)
        (self.root / 'docs/核对.md').write_text('# 核对', encoding='utf-8')
        self.catalog('| EX | [示例](方案/资料.md) | 维护 | 合成 |')
        self.write(entry())

    def catalog(self, rows):
        self.index.write_text('# 研究总索引\n\n| 前缀 | 专题文件 | 方向 | 领域 |\n'
                              '|---|---|---|---|\n' + rows + '\n', encoding='utf-8')

    def write(self, *records):
        self.topic.write_text('# 合成专题\n\n导读\n\n' + '\n\n'.join(records) + '\n',
                              encoding='utf-8')

    def invoke(self, *args, code=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = research.main([*args, '--json'], root=self.root)
        self.assertEqual(result, code, out.getvalue() + err.getvalue())
        return json.loads(out.getvalue())

    def test_status_post_aliases_and_share_parameters(self):
        self.write(entry(url='https://x.com/Example/status/2136139188940710142'))
        for alias in ('x.com/Example', 'twitter.com/example', 'www.x.com/EXAMPLE',
                      'mobile.twitter.com/Example', 'x.com/i/web'):
            with self.subTest(alias=alias):
                url = f'https://{alias}/status/2136139188940710142?Yg=example&s=19'
                result = self.invoke('search', '--source', url)
                self.assertEqual([e['id'] for e in result['results']], ['EX-001'])

    def test_post_normalization_is_narrow(self):
        for url in ('https://example.org/Example/status/123', 'https://x.com.example.org/a/status/123',
                    'https://twitter.com/a/status/abc', 'https://x.com/a/status/123/photo/1',
                    'https://x.com/a', 'https://x.com/search', 'https://x.com:8443/a/status/123'):
            with self.subTest(url=url):
                self.write(entry(url=url + '?id=1'))
                self.assertEqual(self.invoke('search', '--source', url + '?id=2')['total'], 0)
        self.write(entry(url='https://x.com/a/status/123'))
        self.assertEqual(self.invoke('search', '--source', 'https://x.com/a/status/124')['total'], 0)
        self.assertEqual(self.invoke('search', '--source', 'https://x.com.evil.invalid/a/status/123')['total'], 0)
        for origin in ('https://example.org/item', 'https://x.com/example/lists/321'):
            self.write(entry(url=origin + '?s=19&Yg=example'))
            self.assertEqual(self.invoke('search', '--source', origin)['total'], 0)

    def test_bidirectional_related_links_and_separate_local_anchors(self):
        self.write(entry(url='../../核对.md#不同做法', related='EX-002'),
                   entry('EX-002', url='../../核对.md#另一项', related='EX-001'))
        result = self.invoke('check', '--strict')
        self.assertEqual(result['by_status'], {'待验证': 2})
        self.assertEqual(result['by_prefix'], {'EX': 2})
        self.assertEqual(result['duplicates'], [])

    def test_status_and_cross_topic_lookup_return_path_and_line(self):
        self.catalog('| EX | [示例](方案/资料.md) | 维护 | 合成 |\n'
                     '| PM | [计划](计划.md) | 总控 | 借鉴 |')
        ref = entry('PM-001', '新旧方案', state='暂缓', related='EX-001 等复核')
        ref = ref.replace('- **来源** [参考](https://example.org/item?id=5)', '- **来源** EX-001')
        (self.base / '计划.md').write_text('# 计划\n' + ref, encoding='utf-8')
        result = self.invoke('search', 'ｅｘ-001', '--limit', '1', '--full')
        self.assertEqual((result['total'], result['results'][0]['id']), (2, 'EX-001'))
        self.assertEqual(result['results'][0]['line'], 5)
        self.assertTrue(result['results'][0]['path'].endswith('方案/资料.md'))
        self.assertEqual(result['results'][0]['fields']['适用'], '研究流程')
        hits = self.invoke('search', '新旧', '复核', '--status', '暂缓', '--prefix', 'pm')
        self.assertEqual([x['id'] for x in hits['results']], ['PM-001'])
        self.assertEqual(self.invoke('search', '新旧', '--status', '待验证')['total'], 0)
        self.assertEqual(self.invoke('search', '--source', 'https://example.org/item?id=5')['total'], 2)
        self.assertEqual(self.invoke('check')['duplicates'], [])

    def test_markdown_spacing_and_five_states(self):
        self.write(*(entry(f'EX-{i:03}', state=status).replace('\n-', '\n\n-', 1)
                     for i, status in enumerate(research.STATES, 1)))
        self.assertEqual(self.invoke('check')['entries'], 5)
        self.assertEqual(self.invoke('search', '--status', '已采用')['total'], 1)

    def test_duplicate_sources_are_advisory_and_do_not_rewrite_originals(self):
        self.write(entry(url='https://GITHUB.COM:443/Org/Repo.git/?utm_source=abc#intro'),
                   entry('EX-002', url='https://github.com/org/repo'),
                   entry('EX-003', url='https://github.com/org/repo?tab=readme'),
                   entry('EX-004', url='https://x.com/a/status/321'),
                   entry('EX-005', url='https://twitter.com/b/status/321?s=20'))
        before = self.topic.read_bytes()
        groups = self.invoke('check')['duplicates']
        self.assertEqual(groups, [['EX-001', 'EX-002'], ['EX-004', 'EX-005']])
        self.assertEqual(self.topic.read_bytes(), before)

    def test_wrong_field_order_extra_lines_dates_and_reasons(self):
        changes = [
            ('## EX-001', '## EX-01', '标题'), ('## EX-001', '## BAD-001', '不属于'),
            ('**要点**', '**状态**', '要点'), ('资料采集', '资料采集\n多余说明', '恰好六行'),
            ('研究流程', '', '适用'), ('2026-12-25', '2026-02-29', '有效日期'),
            (' · 合成资料 · ', ' ·  · ', '有效日期'), ('待验证', '建议采用', '状态词'),
            (' · 仅测试', '', '依据'), ('[核对](../../核对.md)', '未填写', '关联'),
            ('[参考](https://example.org/item?id=5)', '无链接', '来源'),
        ]
        for old, new, reason in changes:
            with self.subTest(new=new):
                self.write(entry().replace(old, new))
                errors = self.invoke('check', code=1)['errors']
                self.assertIn(reason, errors[0])
                self.assertIn('资料.md:', errors[0])

    def test_duplicate_ids_and_broken_or_self_references(self):
        self.write(entry(related='EX-998 或 EX-001'), entry(title='重复编号'))
        errors = '\n'.join(self.invoke('check', code=1)['errors'])
        for message in ('重复编号', '无效关联编号 EX-998', '无效关联编号 EX-001'):
            self.assertIn(message, errors)
        self.write(entry(related='[EX-999](../../核对.md)'))
        self.assertIn('EX-999', self.invoke('check', code=1)['errors'][0])

    def test_cyclic_source_aliases_are_not_evidence(self):
        self.write(*(entry(a).replace('[参考](https://example.org/item?id=5)', b)
                     for a, b in [('EX-001', 'EX-002'), ('EX-002', 'EX-001')]))
        self.assertIn('循环', self.invoke('check', code=1)['errors'][0])

    def test_catalog_and_prefix_collisions_pending_topics_and_strict_mode(self):
        base = '| EX | [示例](方案/资料.md) | 维护 | 合成 |\n'
        self.catalog(base + '| NEXT | `另一专题.md` | 业务 | 并行 |')
        self.assertEqual(self.invoke('check')['pending'], ['NEXT'])
        self.assertIn('NEXT', self.invoke('check', '--strict', code=1)['errors'][0])
        for row in ('| AN | [重复路径](方案/资料.md) | 维护 | 合成 |',
                    '| EX | [重复前缀](另一专题.md) | 维护 | 合成 |',
                    '| AN | [已登记但不存在](另一专题.md) | 业务 | 合成 |',
                    '| AN | [越界](../核对.md) | 业务 | 合成 |'):
            with self.subTest(row=row):
                self.catalog(base + row)
                self.assertTrue(self.invoke('check', code=1)['errors'])

    def test_malformed_link_missing_file_and_disallowed_paths(self):
        for url in ('../../缺失.md', '../../../../outside.md', '/opaque/example.md',
                    'file:///opaque/example.md', 'https:///missing-host', 'https://a.invalid:bad',
                    'javascript:void(0)', 'https://name@a.invalid/page',
                    '../../%2E%2E/data/hidden.md', 'https://example.org/a b'):
            with self.subTest(url=url):
                self.write(entry(url=url))
                self.assertIn('来源', self.invoke('check', code=1)['errors'][0])
        self.write(entry(related='[存在](../../核对.md) [不存在](../../另一份.md)'))
        self.assertIn('关联', self.invoke('check', code=1)['errors'][0])
        self.write(entry(related='[存在](../../核对.md) [残缺]('))
        self.assertIn('不完整', self.invoke('check', code=1)['errors'][0])

    def test_links_and_hardlinks_in_catalog_are_never_opened(self):
        outside = self.root / '合成.md'
        outside.write_text('# 不读取的合成内容', encoding='utf-8')
        alias = self.base / '链接.md'
        try:
            os.link(outside, alias)
        except OSError as exc:
            self.skipTest(str(exc))
        self.catalog('| EX | [示例](方案/资料.md) | 维护 | 合成 |\n'
                     '| ALT | [替身](链接.md) | 维护 | 合成 |')
        self.assertIn('硬链接', self.invoke('check', code=1)['errors'][0])
        try:
            (self.base / '别名').symlink_to(self.root, target_is_directory=True)
        except OSError as exc:
            self.skipTest(str(exc))
        self.assertTrue(any('跟随链接目录' in e for e in self.invoke('check', code=1)['errors']))

    def test_no_network_no_writes_or_evidence_content_reads(self):
        captured = []
        original = Path.read_text

        def logged(path, **kwargs):
            captured.append(path)
            return original(path, **kwargs)

        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        with patch.object(Path, 'read_text', logged), \
             patch('socket.socket', side_effect=AssertionError('offline')):
            self.assertEqual(self.invoke('check')['errors'], [])
            self.assertEqual(self.invoke('search', '资料采集')['total'], 1)
        self.assertEqual(set(captured), {self.index, self.topic})
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_broken_index_and_missing_arguments_return_nonzero(self):
        self.index.write_bytes(b'\xff')
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(research.main(['check'], root=self.root), 2)
            with self.assertRaises(SystemExit) as exc:
                research.main([], root=self.root)
            self.assertEqual(exc.exception.code, 2)
        self.assertNotIn('Traceback', err.getvalue())

    def test_cli_plain_text_reports_reference_and_duplicate_ids(self):
        self.write(entry(), entry('EX-002', title='交接方法'))
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(research.main(['search', '交接', '--full'], root=self.root), 0)
            self.assertEqual(research.main(['check', '--duplicates'], root=self.root), 0)
        for text in ('EX-002', '资料.md:13', '合并同源候选', '同源候选 EX-001、EX-002'):
            self.assertIn(text, out.getvalue())

    def test_unindexed_content_is_not_read(self):
        (self.base / '未登记.md').write_bytes(b'\xff')
        errors = self.invoke('check', code=1)['errors']
        self.assertEqual(len(errors), 1)
        self.assertIn('未登记到总索引', errors[0])
        self.assertEqual(self.invoke('search', '资料采集', code=1)['total'], 1)

    def test_missing_topic_heading_invalid_encoding_and_empty_topic(self):
        for raw in (b'\xff', entry().encode('utf-8'), b'# Empty\n'):
            with self.subTest(raw=raw[:4]):
                self.topic.write_bytes(raw)
                self.assertTrue(self.invoke('check', code=1)['errors'])
