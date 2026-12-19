"""Activity destinations enrich history without changing personnel counts."""
from io import BytesIO
from pathlib import Path
import tempfile
import unittest

from openpyxl import load_workbook

from medical_admin.db import Store, ValidationError
from medical_admin.excel import preview, workbook


class ActivityDestinations(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store=Store(Path(temp.name)/'flow.sqlite3')
        self.date='2026-01-01'
        self.source,self.host=self.store.apply([dict(entity='departments',effective=self.date,
            data=dict(name=name,category='临床',status='启用')) for name in ('正式科室','接收科室')])['ids']
        self.staff=self.store.apply([dict(entity='people',effective=self.date,
            data=dict(name='合成甲',employee_no='0010',status='在职',department=self.source,
                      category='医生',completed_date=self.date))])['ids'][0]

    def activity(self, **extra):
        data=dict(person=self.staff,kind='培训',destination='合成学习',off_duty='不脱岗',
                  start=self.date,end='2026-01-20',status='有效')
        data.update(extra)
        return dict(entity='activities',data=data,effective=self.date)

    def test_optional_fields_round_trip_as_references_and_plain_text(self):
        self.store.apply([self.activity(host_department=self.host),
                          self.activity(kind='外派',destination='新疆某院',support_task='任务-01',
                                        start='2026-03-01',end='2026-03-20',off_duty='脱岗')])
        view=self.store.view(self.date)
        self.assertEqual(view['stats']['off_duty'],0)
        self.assertEqual(view['data']['people'][0]['current_department'],self.source)
        data=workbook('activities',view['data']['activities'],view['data'],self.date)
        book=load_workbook(BytesIO(data))
        headers=[cell.value for cell in book.active[1]]
        self.assertEqual(book.active.cell(2,headers.index('院内接收科室')+1).value,'接收科室')
        self.assertEqual(book.active.cell(3,headers.index('支援任务')+1).value,'任务-01')
        book.close()
        result=preview(self.store,'activities',data,self.date)
        self.assertFalse(result['errors'])
        self.assertFalse(result['changes'])

    def test_invalid_optional_destinations_and_inactive_links_are_rejected_atomically(self):
        for fields in (dict(host_department='unknown'),dict(kind='外派',host_department=self.host),
                       dict(kind='进修',support_task='任务01')):
            with self.subTest(fields=fields),self.assertRaises(ValidationError):
                self.store.apply([self.activity(**fields)])
        self.assertEqual(self.store.view(self.date)['data']['activities'],[])
        identifier=self.store.apply([self.activity(host_department=self.host)])['ids'][0]
        cancel=dict(entity='departments',id=self.host,effective='2026-02-01',
                    data=dict(name='接收科室',category='临床',status='停用'))
        with self.assertRaises(ValidationError):
            self.store.apply([cancel])
        returned=self.activity(host_department=self.host,returned='2026-01-21')
        self.store.apply([dict(returned,id=identifier,effective='2026-01-21'),cancel])
        before=self.store.view('2026-01-15')['data']['activities'][0]
        self.assertEqual((before['current_status'],before['host_department']),('进行中',self.host))
