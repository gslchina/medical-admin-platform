"""Synthetic sixth-batch ledgers. Never use a workstation database."""
import base64
import json
import sqlite3
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import test_http
from medical_admin.db import ClosingConnection


class ConsultationHTTP(unittest.TestCase):
    request = test_http.HttpWorkflow.request
    tearDown = test_http.HttpWorkflow.tearDown
    path = '/api/consultations'

    def setUp(self):
        test_http.HttpWorkflow.setUp(self)
        self.dept, self.other = [test_http.HttpWorkflow.add(self, s)['ids'][0] for s in ('合成康复科','合成内科')]
        self.staff = self.store.apply([dict(entity='people',effective='2026-01-01',data=dict(
            employee_no=f'00{i}',name=f'合成医师{i}',department=self.other,category='医生',status='在职'))
            for i in (1,2)])['ids']

    def read(self, month='2026-03'):
        return self.request(self.path+'?month='+month)

    def post(self, action='save', **fields):
        return self.request(self.path, dict(revision=self.read()['revision'],action=action,**fields))

    def fail_request(self, status, path, *args, **kw):
        with self.assertRaises(HTTPError) as caught:
            self.request(path,*args,**kw)
        with caught.exception as response:
            self.assertEqual(response.code,status)
            return response.read().decode('utf-8')

    def event(self, **fields):
        return dict(kind='MDT',department=self.dept,planned='2026-03-30',time='09:00',
                    location='合成讨论室',invited=[self.dept,self.other],notified=[self.other],
                    cases=[dict(number='00017',discussed=False)]) | fields

    def held(self, **fields):
        return self.event(**(dict(status='已举行',actual='2026-03-31',attended=[self.other],people=self.staff,
                              cases=[dict(number='00017',discussed=True)]) | fields))

    def item(self, key):
        return next(i for i in self.read()['items'] if i['id']==key)

    def restore(self, path):
        return self.request('/api/restore',dict(file=base64.b64encode(path.read_bytes()).decode()))

    def test_actual_month_one_event_many_cases_and_invitations(self):
        numbers = [dict(number=f'000{i}',discussed=i!=4) for i in range(1,5)]
        guests = [dict(hospital=h,experts='合成专家') for h in ['甲院','乙院']]
        key = self.post(entry=self.held(cases=numbers,partners=guests))['id']
        self.post(id=key,entry=dict(archived='2026-04-06'))
        row = self.item(key)
        self.assertEqual((row['notified'],row['attended'],row['people']),([self.other],[self.other],self.staff))
        self.assertEqual(row['cases'],numbers)
        self.assertEqual(len(row['missing']),4)
        report = self.read()['summary']
        for name,value in dict(held=1,mdt=1,cases=3,incoming=1,outgoing=0,missing=1).items():
            self.assertEqual(report['counts'][name],value)
            self.assertEqual(report['ids'][name],[key] if value else [])
        self.assertEqual(self.read('2026-04')['summary']['counts']['held'],0)
        self.assertNotIn('"0001"',json.dumps(report))
        self.assertEqual(report['case_indices'],{key:[0,1,2]})
        self.assertNotIn('合成讨论室',json.dumps(self.request('/api/office'),ensure_ascii=False))

    def test_moves_pending_cancelled_and_repeat_case(self):
        key = self.post(entry=self.event())['id']
        for day in ('2026-04-03','2026-04-08'):
            self.post(id=key,entry=dict(planned=day))
        self.assertEqual(len(self.item(key)['changes']),2)
        self.assertEqual(self.read('2026-04')['summary']['ids']['pending'],[key])
        self.post(entry=self.event(status='已取消'))
        self.post(entry=self.held())
        self.post(entry=self.held(actual='2026-03-29'))
        result = self.read()
        self.assertEqual(len(result['items']),4)
        counts = result['summary']['counts']
        self.assertEqual((counts['held'],counts['mdt'],counts['cases'],counts['cancelled'],counts['pending']),(2,2,2,1,0))
        self.assertEqual(list(result['summary']['case_indices'].values()),[[0],[0]])
        self.assertEqual(self.read('2026-04')['summary']['counts']['held'],0)

    def test_outgoing_return_reports_by_person_and_separate_from_approval(self):
        doctors = [dict(person=self.staff[0],returned='2026-03-31',department_report='2026-04-01',
                        office_report='2026-04-02'),dict(person=self.staff[1])]
        partner = dict(hospital='合成协作医院',method='钉钉',reference='00006',approval='已通过')
        key = self.post(entry=self.held(kind='本院外出',cases=[],partners=[partner],doctors=doctors,people=[]))['id']
        item = self.item(key)
        self.assertEqual(item['reports_due'],[self.staff[1]])
        self.assertEqual(len(item['missing']),2)
        self.assertEqual(item['partners'][0]['reference'],'00006')
        report = self.read()['summary']['counts']
        self.assertEqual((report['held'],report['outgoing'],report['mdt'],report['cases']),(1,1,0,0))
        self.assertEqual(self.request('/api/state?date=2026-04-01')['data']['activities'],[])

    def test_reject_unknown_fields_invalid_dates_ambiguous_links_and_duplicate_numbers(self):
        rev = self.read()['revision']
        for invalid in (dict(patient='不要写入'),dict(cases=[dict(number=12,discussed=False)]),
                        dict(cases=self.event()['cases']*2),dict(notified=['unknown']),
                        dict(invited=[],notified=[self.other]),dict(department='bad'),dict(people=['bad']),
                        dict(status='已举行',actual=''),dict(status='已举行',actual='2026-02-30'),
                        dict(status='已取消',actual='2026-03-08'),dict(time='27:30'),
                        dict(kind='外请来院',partners=[]),dict(partners=[dict(hospital='同名')]*2),
                        dict(partners=[dict(hospital='甲院',id='other')]),
                        dict(kind='本院外出',partners=[dict(hospital='合成')],cases=[],
                             doctors=[dict(person=self.staff[0],office_report='2026-03-30')])):
            with self.subTest(fields=invalid):
                self.fail_request(400,self.path,dict(revision=rev,action='save',entry=self.event(**invalid)))
        self.assertEqual(self.read()['revision'],rev)
        self.assertFalse(self.read()['enabled'])
        self.assertEqual(list(self.server.backups.glob('before-consultations-*')),[])
        self.fail_request(400,self.path+'?month=2026-00')
        self.fail_request(400,self.path+'?month=invalid')

    def test_session_token_revision_and_stable_id(self):
        rev=self.read()['revision']
        body=dict(action='save',entry=self.event(),revision=rev)
        self.fail_request(403,self.path,body,token=False)
        self.fail_request(400,self.path,dict(body,revision=True))
        first=self.request(self.path,body)
        self.fail_request(409,self.path,body)
        self.fail_request(400,self.path,dict(body,revision=first['revision'],id='unknown'))
        self.assertEqual(len(self.read()['items']),1)
        self.request('/api/auth/logout',{})
        self.fail_request(401,self.path)
        self.fail_request(401,self.path,body)

    def test_first_write_rollback_version_and_restore(self):
        self.assertFalse(self.read()['enabled'])
        with patch('medical_admin.migrations.log_migration',side_effect=sqlite3.OperationalError('synthetic')):
            self.fail_request(400,self.path,dict(revision=self.read()['revision'],action='save',entry=self.event()))
        self.assertFalse(self.read()['enabled'])
        first=self.post(entry=self.event())
        old=self.server.backups/first['before_migration']
        self.assertTrue(self.store.valid_backup(old))
        before=self.read()['items']
        backup=self.store.backup(self.server.backups)
        self.post(id=first['id'],entry=dict(status='已取消'))
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM migration_log WHERE kind='consultations'").fetchone()[0],1)
        self.restore(backup)
        self.assertEqual(self.read()['items'],before)
        self.restore(old)
        self.assertFalse(self.read()['enabled'])
        self.assertEqual(self.read()['items'],[])
        self.assertIn('before_migration',self.post(entry=self.event()))

    def test_reject_invalid_consultation_backups_without_overwriting(self):
        self.post(entry=self.event())
        before=self.read()
        for sql in ("UPDATE consultation_events SET payload='{}'",
                    "UPDATE meta SET value='99' WHERE key='consultation_schema_version'",
                    "DELETE FROM migration_log WHERE kind='consultations'"):
            damaged=self.store.backup(self.server.backups)
            with sqlite3.connect(damaged,factory=ClosingConnection) as c:c.execute(sql)
            self.assertFalse(self.store.valid_backup(damaged))
            self.fail_request(400,'/api/restore',dict(file=base64.b64encode(damaged.read_bytes()).decode()))
            self.assertEqual(before,self.read())

    # Generated test-only values, never workstation credentials or real invitations.
    phrase = 'synthetic-only-archive-2026'

    def invitation(self, method='纸质'):
        result=self.post(entry=self.held(partners=[dict(hospital='合成外院',method=method,approval='已通过')]))
        item=self.item(result['id'])
        return item['id'],item['partners'][0]['id']

    def upload(self, key, partner, slot='邀请证明', raw=b'synthetic-original-only', name='合成机密资料.txt', **fields):
        body=dict(id=key,partner=partner,slot=slot,name=name,file=base64.b64encode(raw).decode(),
                  password=self.phrase,confirm=self.phrase)
        return self.post('upload',**(body|fields))

    def retrieve(self, key, file, mode='preview', **extras):
        return self.request(self.path+'/file',dict(id=key,file=file,mode=mode,password=self.phrase,**extras))

    def test_archives_separate_proof_approval_history_and_name_protection(self):
        key,other=self.invitation()
        self.assertTrue(self.read()['archive']['available'])
        self.assertFalse(self.read()['archive']['configured'])
        self.upload(key,other,'联系凭证')
        self.upload(key,other,'审批截图')
        self.assertEqual(len(self.item(key)['missing']),3)
        first=self.upload(key,other)['file']
        second=self.upload(key,other,raw=b'second-copy')['file']
        self.assertNotEqual(first,second)
        self.upload(key,other,'纸质审批原档')
        self.assertEqual(self.item(key)['missing'],['会诊资料待归档'])
        self.assertEqual(self.retrieve(key,first),b'synthetic-original-only')
        self.assertEqual(self.retrieve(key,second,'download'),b'second-copy')
        self.assertTrue(self.read()['archive']['configured'])
        self.assertEqual(self.request('/api/office')['files'],[])
        self.assertEqual(self.request('/api/training')['files'],[])
        payload=json.dumps(self.read(),ensure_ascii=False).encode()
        self.assertNotIn('合成机密资料'.encode(),payload)
        backup=self.store.backup(self.server.backups).read_bytes()
        for marker in (b'synthetic-original-only','合成机密资料'.encode(),self.phrase.encode()):
            self.assertNotIn(marker,backup)
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT file,action FROM consultation_access ORDER BY rowid').fetchall()[0][0],first)
            self.assertEqual([r[0] for r in c.execute('SELECT action FROM consultation_access ORDER BY rowid')],['预览','下载'])
        self.assertEqual(len(self.item(key)['files']),5)

    def test_archive_access_requires_login_token_correct_password_and_owner(self):
        key,partner=self.invitation()
        key2,_=self.invitation()
        file=self.upload(key,partner)['file']
        data=dict(id=key,file=file,mode='preview',password=self.phrase)
        path=self.path+'/file'
        self.fail_request(403,path,data,token=False)
        self.fail_request(404,path+'?id='+file)
        self.fail_request(400,path,dict(data,id=key2))
        self.fail_request(400,path,dict(data,password='different-strong-passphrase'))
        self.fail_request(400,path,dict(data,mode='redirect'))
        self.request('/api/auth/logout',{})
        self.fail_request(401,path,data)

    def test_bad_archive_write_does_not_initialize_or_rebind_material(self):
        key,partner=self.invitation(method='钉钉')
        payload=dict(action='upload',id=key,partner=partner,slot='邀请证明',revision=self.read()['revision'],
                     file='dGVzdA==',name='sample.txt',password=self.phrase,confirm=self.phrase)
        for bad in (dict(confirm='no'),dict(password='x',confirm='x'),dict(password='',confirm=''),
                    dict(name='unsafe.svg'),dict(slot='纸质审批原档'),dict(partner='unknown'),
                    dict(slot='other'),dict(name='bad.jpg'),dict(file='..')):
            self.fail_request(400,self.path,payload|bad)
        self.assertFalse(self.read()['archive']['configured'])
        self.upload(key,partner,'钉钉审批原档')
        payload['revision']=self.read()['revision']
        self.fail_request(400,self.path,payload|dict(password='another-archive-phrase'))
        for partners in ([],[dict(id=partner,hospital='另一家',method='钉钉')]):
            self.fail_request(400,self.path,dict(action='save',revision=payload['revision'],id=key,entry=dict(partners=partners)))
        self.assertEqual(len(self.item(key)['files']),1)
        self.assertEqual(self.item(key)['partners'][0]['hospital'],'合成外院')

    def test_encrypted_backup_portable_to_clean_store_and_pre_archive_recovery(self):
        key,partner=self.invitation()
        old=self.store.backup(self.server.backups)
        file=self.upload(key,partner)['file']
        backup=self.store.backup(self.server.backups)
        with self.store.connect() as c:
            encrypted=c.execute('SELECT content FROM consultation_files').fetchone()[0]
        clean=test_http.HttpWorkflow()
        clean.setUp()
        try:
            clean.request('/api/restore',dict(file=base64.b64encode(backup.read_bytes()).decode()))
            loaded=clean.request(self.path+'/file',dict(id=key,file=file,mode='download',password=self.phrase))
            self.assertEqual(loaded,b'synthetic-original-only')
            with clean.store.connect() as c:
                self.assertEqual(c.execute('SELECT content FROM consultation_files').fetchone()[0],encrypted)
        finally:clean.tearDown()
        self.restore(old)
        self.assertFalse(self.read()['archive']['configured'])
        self.assertFalse(self.item(key)['files'])
        self.restore(backup)
        self.assertEqual(self.retrieve(key,file),b'synthetic-original-only')

    def test_backup_rejects_damaged_ciphertext_and_orphan_files(self):
        key,partner=self.invitation()
        file=self.upload(key,partner)['file']
        for sql in ("UPDATE consultation_files SET content=x'00'",
                    "UPDATE consultation_files SET partner='other'",
                    "UPDATE consultation_files SET slot='补充材料'",
                    "DELETE FROM consultation_events"):
            damaged=self.store.backup(self.server.backups)
            with sqlite3.connect(damaged,factory=ClosingConnection) as c:c.execute(sql)
            self.assertFalse(self.store.valid_backup(damaged))
            self.fail_request(400,'/api/restore',dict(file=base64.b64encode(damaged.read_bytes()).decode()))
        self.assertEqual(self.retrieve(key,file),b'synthetic-original-only')

    def test_unavailable_protection_fails_closed_without_blocking_ledger(self):
        key,partner=self.invitation()
        with patch('medical_admin.attachments.ConsultationArchive.available',return_value=False):
            self.assertFalse(self.read()['archive']['available'])
            self.fail_request(400,self.path,dict(action='upload',id=key,partner=partner,slot='邀请证明',
                revision=self.read()['revision'],file='dGVzdA==',name='sample.txt',password=self.phrase,confirm=self.phrase))
            self.post(id=key,entry=dict(location='已更新'))
            self.assertFalse(self.item(key)['files'])

    def test_pdf_preview_is_a_page_image_and_download_is_unmodified(self):
        import io
        import pypdfium2 as pdf
        target=io.BytesIO()
        doc=pdf.PdfDocument.new()
        try:
            for width in (240,380):doc.new_page(width,320).close()
            doc.save(target)
        finally:doc.close()
        key,partner=self.invitation()
        file=self.upload(key,partner,raw=target.getvalue(),name='模拟邀请函.pdf')['file']
        first=self.retrieve(key,file)
        self.assertEqual((first['page'],first['pages']),(1,2))
        self.assertTrue(base64.b64decode(first['png']).startswith(b'\x89PNG\r\n\x1a\n'))
        self.assertNotEqual(first['png'],self.retrieve(key,file,page=2)['png'])
        self.fail_request(400,self.path+'/file',dict(id=key,file=file,mode='preview',password=self.phrase,page=3))
        self.assertEqual(self.retrieve(key,file,'download'),target.getvalue())

    def test_office_documents_only_download_and_generic_paths_cannot_read_original(self):
        key,partner=self.invitation()
        file=self.upload(key,partner,raw=b'synthetic-office-package',name='证明.docx')['file']
        self.fail_request(400,self.path+'/file',dict(id=key,file=file,mode='preview',password=self.phrase))
        self.fail_request(400,'/api/office/file?id='+file)
        self.fail_request(400,'/api/training/file?id='+file)
        self.assertEqual(self.retrieve(key,file,'download'),b'synthetic-office-package')

    def test_non_physician_cannot_be_registered_as_an_outgoing_doctor(self):
        other=self.store.apply([dict(entity='people',effective='2026-01-01',
            data=dict(employee_no='0099',name='合成技师',department=self.dept,category='医技',status='在职'))])['ids'][0]
        entry=self.event(kind='本院外出',partners=[dict(hospital='合成医院')],doctors=[dict(person=other)],
                         cases=[],invited=[],notified=[])
        self.fail_request(400,self.path,dict(revision=self.read()['revision'],action='save',entry=entry))

    def test_past_doctor_still_findable_and_no_implicit_absence(self):
        person=self.staff[0]
        key=self.post(entry=self.held(kind='本院外出',people=[],attended=[],cases=[],
            partners=[dict(hospital='示例医院')],doctors=[dict(person=person)]))['id']
        self.store.apply([dict(entity='people',id=person,effective='2026-04-01',
            data=dict(employee_no='001',name='合成医师1',department=self.other,category='医生',status='退休'))])
        info=self.read()
        self.assertEqual(next(p['status'] for p in info['people'] if p['id']==person),'退休')
        self.assertEqual(self.item(key)['doctors'][0]['person'],person)
        self.assertEqual(info['summary']['ids']['outgoing'],[key])
        self.assertTrue(self.store.valid_backup(self.store.backup(self.server.backups)))

    def test_late_addition_after_conflicting_save_is_rejected_and_history_preserved(self):
        key,partner=self.invitation()
        old=self.read()['revision']
        self.post(id=key,entry=dict(location='第二会议室'))
        self.fail_request(409,self.path,dict(action='upload',revision=old,id=key,partner=partner,slot='邀请证明',
            file='dGVzdA==',name='old.txt',password=self.phrase,confirm=self.phrase))
        self.assertEqual(self.item(key)['location'],'第二会议室')
        self.assertEqual(self.item(key)['files'],[])
        self.assertFalse(self.read()['archive']['configured'])
