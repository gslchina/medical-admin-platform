"""Synthetic VTE admissions through the medical office's own Quality API."""
import base64
from io import BytesIO
import sqlite3
from types import SimpleNamespace
import unittest

from openpyxl import load_workbook

import test_quality
from medical_admin.db import ClosingConnection, Conflict, ValidationError
from medical_admin.server import Handler


def admission(ref='00001', **changes):
    return dict(ref=ref, dept='合成甲科', stage='归档') | changes


def answer(status, note=''):
    return dict(status=status, note=note)


def checked(risk):
    result = dict(risk=answer(risk, '合成记录未明确风险' if risk == 'unknown' else ''),
                  initial=answer('pass'), dynamic=answer('pass'), conclusion=answer('no'))
    if risk in ('low', 'both'):
        result['basic'] = answer('pass')
    if risk in ('high', 'both'):
        result.update(bleeding=answer('pass'), prevention=answer('pass'), testing=answer('pass'))
    return result


def encoded(book):
    stream = BytesIO()
    book.save(stream)
    book.close()
    return base64.b64encode(stream.getvalue()).decode('ascii')


class WorkbenchVTE(unittest.TestCase):
    setUp = test_quality.QualityLedger.setUp
    call = test_quality.QualityLedger.call
    listing = test_quality.QualityLedger.listing

    def plan(self, *rows, **changes):
        options = dict(kind='vte', mode='direct', inspectors=self.people[:1],
                       rows=list(rows), rate='100') | changes
        return test_quality.QualityLedger.plan(self, **options)

    def publish(self, *rows, **changes):
        task = self.service.change(self.plan(*rows, **changes))['task']
        return [row['id'] for row in self.listing()['rows']
                if row['task'] == task and row['state'] != 'excluded']

    def detail(self, item):
        return self.call('detail', id=item)

    def version(self, item):
        return dict(id=item, revision=self.detail(item)['revision'])

    def submit(self, item, answers):
        current = self.version(item)
        self.call('submit_case', **current, items=[current], answers=answers)

    def test_vte_template_import_preserves_text_numbers_before_dispatch(self):
        template = self.call('template', kind='vte')['file']
        book = load_workbook(BytesIO(base64.b64decode(template)))
        self.assertEqual(book.active['E1'].value, '主治医师工号')
        book.active.append(['00021', '合成甲科', '', '运行', '001'])
        file = encoded(book)
        rows = self.call('roster', kind='vte', file=file)['rows']
        self.assertEqual(self.listing()['rows'], [])
        with self.assertRaises(ValidationError):
            self.call('roster', kind='running', file=file)
        item, = self.publish(*rows)
        result = self.detail(item)
        self.assertEqual((result['ref'], result['stage'], result['physician_no']), ('00021', '运行', '001'))

    def test_monthly_sample_and_roster_bind_one_admission_to_one_physician(self):
        self.store.apply([dict(entity='people', effective='2026-01-01',
            data=dict(name='合成技师', employee_no='004', category='医技', status='在职',
                      department=self.deps[0]))])
        first = admission(physician_no='001')
        for number in (1, '1', '002', '003', '004', '999'):
            with self.subTest(number=number), self.assertRaises(ValidationError):
                self.plan(admission(physician_no=number))
        with self.assertRaises(ValidationError):
            self.plan(first, dict(first, event='另一次', stage='运行'))
        with self.assertRaises(ValidationError):
            self.plan(first, mode='monthly', unit='event')
        with self.assertRaises(ValidationError):
            self.plan(admission(name='合成姓名'))
        rows = [first, admission('00002', stage='运行')]
        preview = self.plan(*rows, mode='monthly', rate='50')
        with self.assertRaises(Conflict):
            self.service.change(dict(preview, rows=[dict(first, physician_no='000'), rows[1]]))
        self.assertEqual(self.listing()['rows'], [])
        self.assertEqual(self.service.change(preview)['selected'], 1)
        view = self.listing()
        self.assertEqual((view['tasks'][0]['population'], len(view['queues']['pending'])), (2, 1))
        self.assertEqual({r['ref']: self.detail(r['id'])['physician_no'] for r in view['rows']},
                         {'00001': '001', '00002': ''})
        self.store.check_backup(self.store.path)

    def test_assignment_and_doctor_numbers_survive_directory_changes(self):
        self.assertEqual({p['id'] for p in self.listing()['people'] if p['inspector']}, set(self.people))
        first, = self.publish(admission(physician_no='001'), mode='special')
        stale = self.plan(admission('00002', physician_no='001'), mode='special')
        snapshot = self.detail(first)
        self.assertEqual((snapshot['worker'], snapshot['physician_no']), ('同名人员 · 000', '001'))
        self.store.apply([dict(entity='people', id=person, effective='2026-12-01',
            data=dict(name='合成变更', employee_no=number, category='医生', department=self.deps[index],
                      status='在职' if index == 0 else '离职'))
            for index, (person, number) in enumerate(zip(self.people, ('990', '991')))])
        with self.assertRaises(Conflict):
            self.service.change(stale)
        with self.assertRaises(ValidationError):
            self.plan(admission(physician_no='001'))
        self.assertEqual([(p['employee_no'], p['inspector']) for p in self.listing()['people']],
                         [('990', False)])
        direct, = self.publish(admission('00002', physician_no='990'))
        self.assertEqual(self.detail(direct)['physician_no'], '990')
        self.assertEqual(self.detail(first), snapshot)
        self.store.check_backup(self.store.path, for_restore=True)

    def test_exact_stage_requirements_and_manual_conclusion(self):
        form = self.listing()['catalog']['vte']
        self.assertTrue(form['hospital_vte'])
        self.assertEqual({f['key'] for f in form['fields']}, set(checked('both')))
        risks = ('low', 'high', 'both', 'unknown')
        items = self.publish(*(admission(f'{n:05}') for n in range(len(risks))))
        self.assertEqual(len(items), len(risks))
        for item, risk in zip(items, risks):
            valid = checked(risk)
            for key in valid:
                with self.subTest(risk=risk, missing=key), self.assertRaises(ValidationError):
                    self.submit(item, {k: v for k, v in valid.items() if k != key})
            for key in checked('both').keys() - valid.keys():
                for value in (answer('pass'), answer('pending', '合成残留说明')):
                    with self.subTest(risk=risk, unrelated=key, value=value), self.assertRaises(ValidationError):
                        self.submit(item, valid | {key: value})
            for key, value in [('dynamic', answer('na', '合成说明')), ('initial', answer('fail', ' ')),
                               ('conclusion', answer('pass')), ('conclusion', answer('pending'))]:
                with self.subTest(risk=risk, key=key, value=value), self.assertRaises(ValidationError):
                    self.submit(item, valid | {key: value})
            if risk == 'unknown':
                with self.assertRaises(ValidationError):
                    self.submit(item, dict(valid, risk=answer('unknown', ' ')))
                valid['conclusion'] = answer('yes', '合成检查后人工判为缺陷病历')
            self.assertEqual(self.detail(item)['state'], 'accepted')
            self.submit(item, valid)
            row = self.detail(item)
            self.assertTrue(row['complete'])
            self.assertEqual((row['checked'], row['required']), (len(valid), len(valid)))
            self.assertEqual(row['basis'], '昆山市康复医院VTE质控表')
            self.assertEqual(row['defect'], valid['conclusion']['status'])
            self.assertEqual(row['grade'], '')
            self.assertEqual(row['result']['answers'], valid)
            if risk == 'unknown':
                self.assertEqual(row['nIssues'], 0)
                with self.assertRaises(ValidationError):
                    self.call('review', **self.version(item), note='')
        self.assertEqual(self.listing()['queues']['review'], items)
        self.store.check_backup(self.store.path)

    def test_backup_revalidates_answers_even_when_history_matches(self):
        item, = self.publish(admission())
        data = checked('unknown')
        self.submit(item, data)
        copy = self.store.backup(self.root / 'copies')
        reason = data['risk']['note']
        with sqlite3.connect(copy, factory=ClosingConnection) as con:
            con.execute("UPDATE quality_cases SET result=replace(result, ?, '')", (reason,))
            con.execute("UPDATE quality_history SET snapshot=replace(snapshot, ?, '')", (reason,))
        with self.assertRaises(ValidationError):
            self.store.check_backup(copy, for_restore=True)
        self.assertEqual(self.detail(item)['result']['answers'], data)

    def test_both_stages_share_one_review_rectification_and_restorable_history(self):
        item, = self.publish(admission(physician_no='001'))
        data = dict(checked('both'), dynamic=answer('fail', '合成动态评估记录不全'),
                    testing=answer('na'), conclusion=answer('no', '合成初次判定'))
        self.call('draft', **self.version(item), answers=data)
        draft = self.detail(item)
        self.assertFalse(draft['complete'])
        self.assertEqual((draft['checked'], draft['required']), (7, 8))
        with self.assertRaises(ValidationError):
            self.submit(item, data)
        self.assertEqual(self.detail(item), draft)
        data['testing'] = answer('na', '合成记录不满足院内送检指征')
        self.submit(item, data)
        row = self.detail(item)
        self.assertEqual(row['result']['answers'], data)
        self.assertEqual((row['nIssues'], row['defect'], row['grade']), (1, 'no', ''))
        self.call('return', **self.version(item), note='合成退回意见')
        returned = self.detail(item)
        self.assertEqual(returned['result'], row['result'])
        backup = self.store.backup(self.root / 'copies')
        data['conclusion'] = answer('yes', '合成复核后人工判定')
        self.submit(item, data)
        self.call('rectify', **self.version(item), note='合成整改要求', deadline='2026-12-30')
        self.call('reply', **self.version(item), cause='合成原因', measures='合成措施', proof='合成回报')
        self.call('verify', **self.version(item), note='合成复核')
        final = self.detail(item)
        self.assertEqual((final['state'], final['defect']), ('verified', 'yes'))
        self.assertEqual(final['result']['answers'], data)
        self.assertEqual(self.listing()['queues']['closed'], [item])
        self.assertEqual([entry['action'] for entry in final['history']],
                         ['direct', 'draft', 'submit', 'return', 'submit', 'rectify', 'reply', 'verify'])
        server = SimpleNamespace(store=self.store, backups=self.root / 'copies')
        handler = SimpleNamespace(server=server)
        saved = Handler.restore_database(handler, backup)
        self.assertEqual(self.detail(item), returned)
        Handler.restore_database(handler, server.backups / saved['before_restore'])
        self.assertEqual(self.detail(item), final)

    def test_report_counts_both_stages_once_and_preserves_manual_judgment(self):
        item, = self.publish(admission(physician_no='001'))
        self.submit(item, dict(checked('both'), dynamic=answer('fail', '合成动态评估说明'),
                               testing=answer('na', '合成送检原因'), conclusion=answer('no', '合成综合说明')))
        self.call('review', **self.version(item), note='合成审阅意见')
        book = load_workbook(BytesIO(base64.b64decode(self.call('summary', month=test_quality.MONTH)['file'])))
        self.addCleanup(book.close)
        progress = book['任务进度']
        self.assertEqual([progress.cell(7, i).value for i in (6, 7, 8, 11)], [1, 1, 1, 1])
        self.assertEqual([book['分级与整改'].cell(7, i).value for i in (7, 8, 9)], [None] * 3)
        sheet = book['VTE 明细']
        self.assertEqual(sheet.max_row, 7)
        self.assertEqual([sheet[f'{col}7'].value for col in 'DEGHIKMN'],
                         ['00001', '001', '不符合', '符合', '符合', '不适用', '否', '低危和中高危'])
        self.assertIn('合成综合说明', sheet['L7'].value)
        self.assertIn('合成送检原因', sheet['L7'].value)

    def fill(self, file, answers):
        book = load_workbook(BytesIO(base64.b64decode(file)))
        self.assertEqual(book.sheetnames, ['任务清单', '检查结果'])
        fields = self.listing()['catalog']['vte']['fields']
        choices = {f['key']: f['choices'] for f in fields}
        sheet = book['检查结果']
        for n in range(7, sheet.max_row + 1):
            item, key = sheet.cell(n, 2).value, sheet.cell(n, 10).value
            value = answers[item].get(key)
            if value:
                sheet.cell(n, 7).value = choices[key][value['status']]
                sheet.cell(n, 9).value = value['note']
        return encoded(book)

    def test_excel_validates_the_whole_batch_and_rechecks_returned_versions(self):
        a, b = self.publish(admission(physician_no='001'), admission('00002'), mode='monthly')
        blank = self.call('export', ids=[a, b])['file']
        data = {a: dict(checked('high'), testing=answer('na', '合成送检不适用原因')),
                b: dict(checked('unknown'), risk=answer('unknown'))}
        incomplete = self.fill(blank, data)
        preview = self.call('preview_excel', file=incomplete)
        self.assertEqual([p['status'] for p in preview['preview']], ['ready', 'invalid'])
        with self.assertRaises(Conflict):
            self.call('import_excel', file=incomplete, **preview)
        self.assertEqual(self.listing()['queues']['pending'], [a, b])
        data[b] = dict(checked('unknown'), basic=answer('pass'))
        extra = self.call('preview_excel', file=self.fill(blank, data))
        self.assertEqual([p['status'] for p in extra['preview']], ['ready', 'invalid'])
        data[b] = dict(checked('unknown'), conclusion=answer('yes', '合成独立判定'))
        ready = self.fill(blank, data)
        preview = self.call('preview_excel', file=ready)
        self.assertEqual(self.call('import_excel', file=ready, **preview)['count'], 2)
        for item in (a, b):
            self.assertEqual(self.detail(item)['result']['answers'], data[item])
        self.call('return', **self.version(a), note='合成退回核对送检依据')
        with self.assertRaises(Conflict):
            self.call('import_excel', file=ready, **preview)
        returned = self.call('export', ids=[a])['file']
        book = load_workbook(BytesIO(base64.b64decode(returned)))
        self.addCleanup(book.close)
        self.assertIn('合成退回核对送检依据', book['任务清单']['C7'].value)
        testing, = [r for r in book['检查结果'].values if r[9] == 'testing']
        self.assertEqual((testing[6], testing[8]), ('不适用', '合成送检不适用原因'))
        data[a]['testing'] = answer('na', '合成补充送检不适用原因')
        resubmitted = self.fill(returned, data)
        self.call('import_excel', file=resubmitted, **self.call('preview_excel', file=resubmitted))
        self.assertEqual(self.detail(a)['result']['answers'], data[a])
        self.assertEqual(self.detail(a)['channel'], 'excel')
        self.assertEqual(self.listing()['queues']['review'], [a, b])
        report = load_workbook(BytesIO(base64.b64decode(self.call('summary', month=test_quality.MONTH)['file'])))
        self.addCleanup(report.close)
        sheet = report['VTE 明细']
        self.assertIsNone(sheet['H7'].value)
        self.assertEqual([sheet[f'{col}8'].value for col in 'HIJK'], [None] * 4)
        self.assertIn(data[b]['risk']['note'], sheet['L8'].value)
        self.assertEqual([sheet[f'{col}8'].value for col in 'MNO'], ['是', '风险未明确', '已送审'])
        self.store.check_backup(self.store.path)
