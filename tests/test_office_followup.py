"""Office extensions use existing IDs, local timestamps and original denominators."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import base64
import tempfile
import unittest

from medical_admin.db import Store, Conflict, ValidationError
from medical_admin.migrations import migrate_office_workflow
from medical_admin.office import Office


class BriefDocument(unittest.TestCase):
    def test_export_rejects_empty_or_invalid_xml_and_round_trips_chinese(self):
        from io import BytesIO
        from zipfile import ZipFile
        from xml.etree import ElementTree
        from medical_admin.office import brief_docx

        for invalid in (None, {}, ' ', '不应截断\x00正文', '\ud800'):
            with self.subTest(invalid=repr(invalid)), self.assertRaises(ValidationError):
                brief_docx(invalid)
        sample = '通报𠮷\n\n  一、交接 & <临床>\n'
        with ZipFile(BytesIO(brief_docx(sample))) as doc:
            self.assertIsNone(doc.testzip())
            for part in ('[Content_Types].xml','_rels/.rels','word/document.xml'):
                root = ElementTree.fromstring(doc.read(part))
            self.assertEqual([n.text or '' for n in root.iter() if n.tag.endswith('}t')],sample.split('\n'))


class OfficeFollowup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.now = datetime(2026, 11, 30, 10, tzinfo=timezone(timedelta(hours=8)))
        self.store = Store(self.root/'test.sqlite3', clock=lambda:self.now,
                           offset=lambda _:timedelta(hours=8))
        self.office = Office(self.store)
        self.deps = self.store.apply([dict(entity='departments', effective='2026-01-01',
            data=dict(name=name, category=kind, status='启用'))
            for name, kind in [('医务科','职能'), ('康复科','临床'), ('治疗科','医技')]])['ids']
        self.people = self.store.apply([dict(entity='people', effective='2026-01-01',
            data=dict(name='同名甲', category='医生', employee_no=number,
                      department=self.deps[0], status='在职')) for number in ['001','002']])['ids']
        migrate_office_workflow(self.store, self.office.read()['revision'])

    def change(self, action, **values):
        return self.office.change(dict(action=action, revision=self.office.read()['revision'], **values))

    def summary(self, **filters):
        return self.office.work_item_summary('2026-12-01', '2026-12-31', **filters)

    def test_progress_files_have_one_owner_survive_backup_and_remove_only_the_linked_version(self):
        key=self.change('work-save', item=dict(title='两次进展'))['item_id']
        files=[]
        for index in (0,1):
            self.change('note',id=key,text=f'交接 {index}')
            result=self.change('upload',id=key,name='通知.txt',reported='2026-11-30',note_index=index,
                               file=base64.b64encode(f'v{index}'.encode('utf-8')).decode())
            files.append(result['items'][0]['notes'][index]['file_ids'][0])
        self.assertEqual(len(set(files)),2)
        self.assertEqual({f['id'] for f in result['files']},set(files))
        for invalid in (True,-1,2,'0'):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                self.change('upload',id=key,name='通知.txt',note_index=invalid,file='YWJj')
        self.assertEqual(self.office.read()['revision'],result['revision'])
        backup=self.store.backup(self.root/'copies')
        other=Store(self.root/'restored.sqlite3')
        with Store(backup).connect() as source,other.connect() as dest:
            Office(other).restore_into(source,dest)
        restored=Office(other).read()
        self.assertEqual(restored['items'][0]['notes'],result['items'][0]['notes'])
        self.assertEqual(restored['files'],result['files'])
        after=self.change('file-delete',file_id=files[0])
        self.assertNotIn('file_ids',after['items'][0]['notes'][0])
        self.assertEqual(after['items'][0]['notes'][1]['file_ids'],files[1:])
        with self.store.connect() as conn:
            conn.execute("UPDATE office_files SET id='other-id'")
        with self.assertRaises(ValidationError):
            self.store.backup(self.root/'copies')

    def test_optional_deadline_and_independent_follow_up(self):
        row = self.change('work-save', item=dict(title='无期限', follow_up='2026-11-28'))['items'][0]
        self.assertEqual((row['date'], row['follow_up']), ('', '2026-11-28'))
        kpis = self.office.work_items()['kpis']
        self.assertEqual(kpis['pending']['ids'], [row['id']])
        self.assertEqual(kpis['overdue']['ids'], [])
        self.assertEqual(kpis['due_this_week']['ids'], [])
        self.now = self.now.replace(month=12, day=2)
        self.change('save', item=dict(row, status='已完成'))
        summary = self.summary()['indicators']
        self.assertEqual(summary['completed']['ids'], [row['id']])
        self.assertIsNone(summary['on_time_rate']['rate'])
        self.assertEqual(self.office.work_items()['kpis']['overdue']['ids'], [])
        self.change('save', item=dict(row, date='2026-12-01'))
        self.assertEqual(self.office.work_items()['kpis']['overdue']['ids'], [row['id']])

    def test_memo_promotes_once_without_copying_files_or_claiming_old_meetings(self):
        memo = self.change('memo-save', item=dict(title='备忘原文', content='原始内容', tags=['值班']))
        key = memo['item_id']
        self.assertEqual(self.office.work_items()['kpis']['pending']['count'], 0)
        result = self.change('upload', id=key, name='原文.txt', file=base64.b64encode(b'original').decode())
        file_id = result['files'][0]['id']
        self.assertEqual(self.office.work_item_summary('2026-11-01','2026-11-30')['missing_creation_count'], 0)
        self.now = self.now.replace(month=12, day=1)
        converted = self.change('memo-convert', id=key, item=dict(title='落实值班', follow_up='2026-12-03'))
        task, = converted['items']
        self.assertEqual((task['kind'], task['id'], task['date'], task['tags']), ('tasks', key, '', ['值班']))
        self.assertEqual(task['memo_source'], dict(title='备忘原文', content='原始内容',
                                                  at='2026-11-30T10:00:00+08:00'))
        self.assertEqual(task['follow_up'], '2026-12-03')
        self.assertEqual([f['id'] for f in converted['files']], [file_id])
        self.assertEqual(self.summary()['indicators']['started']['ids'], [key])
        self.assertEqual(self.office.work_item_summary('2026-11-01','2026-11-30')['detail_ids'], [])
        with self.assertRaises(ValidationError):
            self.change('memo-convert', id=key, item=dict(title='重复转换'))
        with self.assertRaises(Conflict):
            self.office.change(dict(action='memo-convert', id=key, revision=result['revision'], item={}))
        self.assertEqual(self.office.read(), {k:v for k,v in converted.items() if k!='item_id'})
        self.change('save', item=dict(task, content='新内容', memo_source={}))
        self.assertEqual(self.office.read()['items'][0]['memo_source'], task['memo_source'])
        old = self.change('save', item=dict(kind='meetings',title='原来会议',status='待处理',
                                           date='2026-11-30',priority='中'))['items'][-1]
        with self.assertRaises(ValidationError):
            self.change('memo-convert', id=old['id'], item={})
        self.assertEqual(self.office.read()['items'][-1]['kind'],'meetings')

    def test_shared_owners_filter_by_identifier_and_item_is_counted_once(self):
        self.now = self.now.replace(month=12, day=2)
        task = self.change('work-save', item=dict(title='分工', date='2026-12-14',
            owner='旧甲、旧乙', owner_ids=self.people, responsible_dept_ids=self.deps,
            tags=['培训', ' 测试 ', '培训'], important=True))['items'][0]
        self.assertEqual(task['owner_ids'], self.people)
        self.assertEqual(task['responsible_dept_ids'], self.deps)
        self.assertEqual(task['tags'], ['培训', '测试'])
        self.assertTrue(task['important'])
        self.assertNotIn('targets', task)
        self.assertEqual(self.summary()['indicators']['started']['count'], 1)
        self.assertEqual(self.summary(owner='旧甲')['detail_ids'], [])
        for person in self.people:
            self.assertEqual(self.summary(person=person)['detail_ids'], [task['id']])
        self.assertEqual(self.summary(tag='培训')['detail_ids'], [task['id']])
        self.assertEqual(self.summary(tag='未选')['detail_ids'], [])
        for dept in self.deps:
            self.assertEqual(self.summary(department=dept)['detail_ids'], [task['id']])
        before = self.office.read()
        for patch in [dict(owner_ids=['unknown']),dict(responsible_dept_ids=['unknown']),
                      dict(tags=['A', {}]),dict(important='yes'),dict(follow_up='2026-02-30')]:
            with self.subTest(fields=patch), self.assertRaises(ValidationError):
                self.change('save', item=dict(task, **patch))
        self.assertEqual(self.office.read(), before)

    def test_subwork_can_be_assigned_reassigned_and_finished_without_losing_fields(self):
        key = self.change('work-save', item=dict(title='分配子项', date='2026-12-16'))['item_id']
        saved = self.change('checklist-add', id=key, text='核对清单', owner_id=self.people[1],
                            department=self.deps[1], follow_up='2026-12-10')
        entry = saved['items'][0]['checklist'][0]
        self.assertEqual((entry['owner_id'], entry['department'], entry['follow_up']),
                         (self.people[1], self.deps[1], '2026-12-10'))
        self.change('checklist-assign', id=key, sub_id=entry['id'], owner_id=self.people[0],
                    department=self.deps[0], follow_up='2026-12-11')
        done = self.change('checklist-set',id=key,sub_id=entry['id'],done=True)['items'][0]
        unit = done['checklist'][0]
        self.assertEqual((unit['text'],unit['owner_id'],unit['department'],unit['follow_up'],unit['done']),
                         ('核对清单',self.people[0],self.deps[0],'2026-12-11',True))
        self.assertEqual(done['status'], '待处理')
        before = self.office.read()
        with self.assertRaises(ValidationError):
            self.change('checklist-assign',id=key,sub_id=entry['id'],owner_id='absent')
        self.assertEqual(before,self.office.read())

    def test_only_in_period_progress_is_offered_without_changing_indicators(self):
        key = self.change('work-save', item=dict(title='跨月事项',date='2027-01-01'))['item_id']
        self.change('note',id=key,text='上月')
        self.now = self.now.replace(month=12,day=1,hour=0)
        self.change('note',id=key,text='首日要求',note_kind='要求',follow_up='2026-12-15')
        self.now = self.now.replace(day=31,hour=23)
        self.change('note',id=key,text='月底成果',note_kind='进展',highlight=True)
        self.now = self.now.replace(year=2027,month=1,day=1)
        saved = self.change('note',id=key,text='下月')
        task = saved['items'][0]
        self.change('save',item=dict(task,status='已完成'))
        result = self.summary()
        self.assertEqual(result['detail_ids'], [key])
        self.assertEqual(result['progress_only_ids'], [key])
        self.assertEqual(result['indicators']['started']['count'], 0)
        self.assertEqual(result['indicators']['completed']['count'], 0)
        entry = result['items'][0]
        self.assertEqual(entry['period_note_indexes'], [1,2])
        self.assertEqual(entry['notes'][1]['kind'],'要求')
        self.assertTrue(entry['notes'][2]['highlight'])
        self.assertEqual(entry['follow_up'],'2026-12-15')
        self.assertEqual(self.office.work_items()['kpis']['pending']['count'],0)
        copy = self.store.backup(self.root/'copies')
        self.assertEqual(Office(Store(copy)).read()['items'],self.office.read()['items'])
