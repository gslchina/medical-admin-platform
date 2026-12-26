"""Only synthetic workbench assignments, local drafts and in-memory workbooks."""
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest

from openpyxl import load_workbook

from medical_admin import quality, quality_cases
from medical_admin.db import Conflict, ValidationError
from qc_portal import exchange, planning


STAMP = '2026-12-18T10:00:00+08:00'
MONTH = '2026-12'
WORKERS = {'p1': '演示甲 · 0001', 'p2': '演示乙 · 0002'}


def answers(kind='blood'):
    values = {f['key']: dict(status='pass') for f in quality.catalog()[kind]['fields']}
    if kind == 'vte':
        values.update(risk=dict(status='both'), conclusion=dict(status='no'))
    return values


def connect(path):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    return con


def checked_file(encoded, *, missing=False, issue=False):
    book = load_workbook(BytesIO(base64.b64decode(encoded)))
    sheet = book['检查结果']
    for index in range(7, sheet.max_row + 1 - int(missing)):
        sheet.cell(index, 7).value = '符合'
    if issue:
        sheet['G7'], sheet['I7'] = '缺陷', '合成问题'
    buf = BytesIO()
    book.save(buf)
    book.close()
    return base64.b64encode(buf.getvalue()).decode('ascii')


class WorkbenchCases(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'synthetic.sqlite3'
        self.con = connect(self.path)
        self.addCleanup(self.con.close)
        with self.con:
            self.con.execute('CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)')
            quality.create_quality(self.con)
        self.serial = 0

    def publish(self, kind='blood', *, mode='direct', refs=('00001',), worker='p1',
                legacy_running=False, **options):
        self.serial += 1
        rows = [dict(dept='合成康复科', ref=code, event=f'事件{i + 1}') for i, code in enumerate(refs)]
        body = dict(month=MONTH, kind=kind, mode=mode, due='2026-12-31', source='合成清单',
                    method='fixed', inspectors=[worker], rows=rows, rate='100', **options)
        plan = planning.build_plan(body, quality.catalog(), WORKERS, {'id': '', 'name': '医务科'},
                                   seed=f'{self.serial:032x}', id_type=str, keep_case=True)
        # This fixture bypasses workbench preview and writes frozen task settings directly.
        if kind == 'running' and not legacy_running:
            plan['settings']['running80'] = True
        with self.con:
            task = quality._publish(self.con, plan, STAMP)['task']
        return [r[0] for r in self.con.execute(
            'SELECT id FROM quality_cases WHERE task=? ORDER BY id', (task,))]

    def call(self, action, **body):
        with self.con:
            self.con.execute('BEGIN IMMEDIATE')
            result = quality_cases.handle(self.con, action, body, when=STAMP)
            self.assertTrue(self.con.in_transaction)
            return result

    def detail(self, item):
        return self.call('detail', id=item)

    def version(self, item):
        return dict(id=item, revision=self.detail(item)['revision'])

    def submission(self, items, data=None):
        entries = [self.version(item) for item in items]
        return dict(entries[0], answers=answers() if data is None else data, items=entries)

    def test_drafts_and_submission_stay_with_their_own_case_and_event(self):
        a, b, other = self.publish(refs=('00001', '00001', '00002'))
        unrelated, = self.publish('archive')
        self.call('draft', **self.version(b), answers={'consent': {'status': 'fail'}})
        self.assertEqual(self.detail(b)['checked'], 0)
        partial = self.submission([a, b])
        with self.assertRaisesRegex(ValueError, '事件2'):
            self.call('submit_case', **partial)
        self.assertEqual(self.detail(a)['state'], 'accepted')
        second = answers()
        second['consent'] = dict(status='fail', note='合成说明')
        self.call('draft', **self.version(b), answers=second)
        with self.assertRaises(Conflict):
            self.call('submit_case', **partial)
        for ids in ([a], [a, a], [a, other], [a, b, unrelated]):
            with self.subTest(group=ids), self.assertRaises(ValueError):
                self.call('submit_case', **self.submission(ids))
        forged = self.submission([a, b])
        forged['items'][1]['answers'] = answers()
        with self.assertRaises(ValueError):
            self.call('submit_case', **forged)
        with self.assertRaises(ValueError):
            self.call('submit', **self.version(a), answers=answers())
        submitted = self.call('submit_case', **self.submission([a, b]))
        self.assertEqual(submitted['items'], [self.version(a), self.version(b)])
        self.assertEqual([self.detail(i)['nIssues'] for i in (a, b)], [0, 1])
        self.assertTrue(self.detail(b)['complete'])
        self.assertEqual([self.detail(i)['result'] for i in (other, unrelated)], [{}, {}])
        self.call('review', **self.version(a))
        with self.assertRaises(ValueError):
            self.call('review', **self.version(b), note=' ')
        self.call('return', **self.version(b), note='补充依据')
        self.assertEqual(self.detail(b)['result']['answers']['consent']['note'], '合成说明')
        self.call('submit_case', **self.submission([b], second))
        self.assertEqual(self.detail(a)['state'], 'closed')
        self.assertEqual(self.detail(b)['state'], 'submitted')

    def test_multiple_returns_do_not_resubmit_unchecked_prior_answers(self):
        a, b = self.publish(refs=('00001', '00001'))
        self.call('draft', **self.version(b), answers=answers())
        self.call('submit_case', **self.submission([a, b]))
        for item in (a, b):
            self.call('return', **self.version(item), note='补核依据')
        with self.assertRaisesRegex(ValidationError, '事件2 已退回'):
            self.call('submit_case', **self.submission([a, b]))
        self.call('draft', **self.version(b), answers=answers())
        self.call('submit_case', **self.submission([a, b]))
        self.assertEqual([self.detail(i)['state'] for i in (a, b)], ['submitted', 'submitted'])

    def test_seven_checklists_and_missing_specialty_forms(self):
        for kind in quality.catalog():
            with self.subTest(kind=kind):
                item, = self.publish(kind, basis='合成依据')
                data = answers(kind)
                if kind == 'archive':
                    data['1'] = dict(status='fail', note='合成缺陷')
                    data['80'] = dict(status='fail', note='需酌扣')
                    with self.assertRaisesRegex(ValueError, '80'):
                        self.call('submit_case', **self.submission([item], data))
                    data['80']['count'] = 4
                self.call('submit_case', **self.submission([item], data))
                detail = self.detail(item)
                self.assertEqual(detail['grade'], '丙' if kind == 'archive' else '')
                self.assertEqual(detail['checked'], len(data))
        for missing in ('path',):
            item, = self.publish()
            with self.con:
                self.con.execute('UPDATE quality_tasks SET kind=? WHERE id=?', (missing, self.detail(item)['task']))
            with self.assertRaisesRegex(ValidationError, '院内明细'):
                self.call('submit_case', **self.submission([item]))

    def test_offline_remediation_preserves_history_and_filters_old_versions(self):
        item, = self.publish('running')
        self.call('submit_case', **self.submission([item], answers('running')))
        submitted = self.version(item)
        with self.assertRaises(ValueError):
            self.call('rectify', **submitted, note='合成要求', deadline='2026-02-31')
        self.call('rectify', **submitted, note='合成要求', deadline='2026-12-30')
        with self.assertRaises(Conflict):
            self.call('review', **submitted)
        with self.assertRaises(Conflict):
            self.call('verify', **self.version(item), note='尚未回报')
        received = dict(cause='原因', measures='措施', proof='线下记录一')
        self.call('reply', **self.version(item), **received)
        self.call('redo', **self.version(item), note='补充材料')
        self.call('reply', **self.version(item), **dict(received, proof='线下记录二'))
        self.call('verify', **self.version(item), note='复核完成')
        row = self.detail(item)
        self.assertEqual(row['state'], 'verified')
        self.assertEqual(json.loads(row['response'])['proof'], '线下记录二')
        self.assertEqual([e['action'] for e in row['history']],
                         ['direct', 'submit', 'rectify', 'reply', 'redo', 'reply', 'verify'])
        self.assertIn('医务科登记', row['history'][3]['note'])
        self.assertTrue(all('snapshot' not in e and e['at'] == STAMP for e in row['history']))
        first = self.con.execute('SELECT snapshot FROM quality_history WHERE revision=4').fetchone()[0]
        self.assertEqual(json.loads(json.loads(first)['response']), received)

    def test_new_and_legacy_running_workbooks_must_match_each_frozen_task(self):
        old, = self.publish('running', mode='special', legacy_running=True)
        new, = self.publish('running', mode='special')
        ids = [old, new]
        self.assertEqual([self.detail(i)['required'] for i in ids], [6, 107])
        upload = checked_file(self.call('export', ids=ids)['file'])
        preview = self.call('preview_excel', file=upload)
        self.assertEqual([v['status'] for v in preview['preview']], ['ready', 'ready'])
        task = self.detail(new)['task']
        settings = json.loads(self.con.execute(
            'SELECT settings FROM quality_tasks WHERE id=?', (task,)).fetchone()[0])
        with self.con:
            self.con.execute('UPDATE quality_tasks SET settings=? WHERE id=?',
                             (planning.dump({k: v for k, v in settings.items() if k != 'running80'}), task))
        with self.assertRaisesRegex(ValidationError, '版本'):
            self.call('import_excel', file=upload, **preview)
        self.assertEqual([self.detail(i)['state'] for i in ids], ['assigned', 'assigned'])
        with self.con:
            self.con.execute('UPDATE quality_tasks SET settings=? WHERE id=?', (planning.dump(settings), task))
        self.assertEqual(self.call('import_excel', file=upload, **preview)['count'], 2)
        self.assertEqual([self.detail(i)['checked'] for i in ids], [6, 107])
        for i in ids:
            self.call('return', **self.version(i), note='合成补查')
        corrections = self.call('export', ids=ids)['file']
        preview = self.call('preview_excel', file=corrections)
        self.assertEqual(self.call('import_excel', file=corrections, **preview)['count'], 2)
        self.assertEqual([self.detail(i)['grade'] for i in ids], ['', ''])

    def test_audit_failure_rolls_back_all_events_and_concurrent_retry_only_wins_once(self):
        a, b = self.publish(refs=('00001', '00001'))
        self.call('draft', **self.version(b), answers=answers())
        body = self.submission([a, b])
        self.con.execute("""CREATE TEMP TRIGGER reject_second_event BEFORE INSERT ON quality_history
            WHEN NEW.item=2 AND NEW.action='submit' BEGIN SELECT RAISE(ABORT, 'synthetic'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'synthetic'):
            self.call('submit_case', **body)
        self.assertEqual([self.version(i) for i in (a, b)], body['items'])
        start = threading.Barrier(2)

        def submit():
            with closing(connect(self.path)) as con:
                start.wait(timeout=10)
                try:
                    with con:
                        con.execute('BEGIN IMMEDIATE')
                        quality_cases.handle(con, 'submit_case', body)
                except Conflict:
                    return False
                return True

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(submit) for _ in range(2)]
            self.assertEqual(sum(f.result() for f in futures), 1)
        for item in (a, b):
            self.assertEqual([h['action'] for h in self.detail(item)['history']].count('submit'), 1)

    def test_external_manifest_requires_one_worker_and_every_assigned_event(self):
        a, b = self.publish(mode='special', refs=('00001', '00001'))
        direct, = self.publish()
        other, = self.publish(mode='special', worker='p2')
        for ids in ([a], [a, a], [a, b, other], [direct]):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                self.call('export', ids=ids)
        with self.assertRaises(ValidationError):
            self.call('draft', **self.version(a), answers=answers())
        with self.assertRaises(ValidationError):
            self.call('submit_case', **self.submission([a, b]))
        upload = checked_file(self.call('export', ids=[a, b])['file'])
        data = base64.b64decode(upload)
        self.assertNotIn('assignment', exchange.parse(data, quality.catalog())[0])
        manifest = exchange.parse(data, quality.catalog(), include_assignment=True)
        self.assertEqual(manifest[0]['assignment']['worker'], WORKERS['p1'])
        # Simulate an older, structurally valid hand-off with only one event.
        with self.con:
            self.con.execute("UPDATE quality_cases SET state='excluded' WHERE id=?", (b,))
        partial = checked_file(self.call('export', ids=[a])['file'])
        with self.con:
            self.con.execute("UPDATE quality_cases SET state='assigned' WHERE id=?", (b,))
        with self.assertRaisesRegex(ValidationError, '全部待送审'):
            self.call('preview_excel', file=partial)
        with self.con:
            self.con.execute("UPDATE quality_cases SET inspector='p3' WHERE inspector='p1'")
        with self.assertRaisesRegex(ValidationError, '任务、质控员'):
            self.call('preview_excel', file=upload)

    def test_workbook_identity_and_untrusted_files_are_verified_before_approval(self):
        item, = self.publish(mode='monthly')
        file = checked_file(self.call('export', ids=[item])['file'])
        preview = self.call('preview_excel', file=file)
        for key, value in [('month', '2026-11'), ('due', '2026-12-29'), ('title', '另一批任务')]:
            with self.subTest(change=key):
                before = self.detail(item)[key]
                with self.con:
                    self.con.execute(f'UPDATE quality_tasks SET {key}=?', (value,))
                with self.assertRaisesRegex(ValidationError, '任务、质控员'):
                    self.call('import_excel', file=file, **preview)
                with self.con:
                    self.con.execute(f'UPDATE quality_tasks SET {key}=?', (before,))
        for invalid in (None, '', '!!', 'bm90LWFuLXhsc3g='):
            with self.subTest(file=invalid), self.assertRaises(ValueError):
                self.call('preview_excel', file=invalid)
        self.assertEqual(self.detail(item)['state'], 'assigned')

    def test_workbook_preview_rechecks_contents_version_and_monthly_denominators(self):
        a, b = self.publish(mode='monthly', refs=('00001', '00001'))
        blank = self.call('export', ids=[a, b])['file']
        incomplete = checked_file(blank, missing=True)
        preview = self.call('preview_excel', file=incomplete)
        self.assertEqual(preview['preview'][-1]['status'], 'invalid')
        with self.assertRaises(Conflict):
            self.call('import_excel', file=incomplete, **preview)
        self.assertEqual(self.version(a)['revision'], 1)
        file = checked_file(blank, issue=True)
        preview = self.call('preview_excel', file=file)
        with self.assertRaises(Conflict):
            self.call('import_excel', file=checked_file(blank), **preview)
        self.assertEqual(self.call('import_excel', file=file, **preview)['count'], 2)
        self.assertEqual(self.detail(a)['channel'], 'excel')
        self.assertEqual([s['status'] for s in self.call('preview_excel', file=file)['preview']],
                         ['same', 'same'])
        self.call('return', **self.version(a), note='补充说明')
        self.assertEqual(self.call('preview_excel', file=file)['preview'][0]['status'], 'conflict')
        with self.assertRaises(Conflict):
            self.call('import_excel', file=file, **preview)
        resend = checked_file(self.call('export', ids=[a])['file'], issue=True)
        self.call('import_excel', file=resend, **self.call('preview_excel', file=resend))
        self.call('review', **self.version(b))
        self.publish('critical', mode='monthly', refs=(), zero=True)
        book = load_workbook(BytesIO(base64.b64decode(self.call('summary', month=MONTH)['file'])))
        self.addCleanup(book.close)
        report = book['任务进度']
        self.assertEqual([report.cell(7, i).value for i in (7, 8, 10, 11)], [1, 2, 1, 1])
        self.assertIn('零申报', report['D8'].value)
