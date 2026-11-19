"""A4.6 golden assertions: expected values are hand-authored, not production selectors."""
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from make_fixture_db import build
from phase0_support import fixed_clock
from medical_admin.db import Store
from medical_admin.office import Office

class GoldenMedical(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.store,cls.ids=build(Path(cls.temp.name)/'golden')
        cls.view=cls.store.view('2026-11-16')
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def people(self,predicate):return {p['id'] for p in self.view['data']['people'] if predicate(p)}
    def test_A01_A03_employed_rehired_categories(self):
        expected={self.ids['p'+str(i)] for i in range(1,10)}
        actual=self.people(lambda p:p['status'] in ('在职','退休返聘'))
        self.assertEqual(actual,expected)
        for key,value in dict(people=9,rehired=1,doctors=6,technicians=3).items():self.assertEqual(self.view['stats'][key],value)
        self.assertEqual(self.people(lambda p:p['status']=='退休返聘'),{self.ids['p2']})
    def test_A05_activity_boundaries(self):
        rows={a['id']:a for a in self.view['data']['activities']}
        for key,status in [('away1','进行中'),('away2','进行中'),('overdue','到期未确认'),
                           ('returned','已返回'),('endToday','进行中'),('cancelled','已取消')]:
            self.assertEqual(rows[self.ids[key]]['current_status'],status)
    def test_A06_A07_unique_away_and_present(self):
        self.assertEqual(self.people(lambda p:p['off_duty']),{self.ids[k] for k in ['p1','p4','p6']})
        self.assertEqual(self.view['stats']['off_duty'],3)
        self.assertEqual(self.view['stats']['people']-self.view['stats']['off_duty'],6)
    def test_A08_A10_rotation_and_settlement(self):
        self.assertEqual(self.people(lambda p:p['rotation_label']=='轮转'),{self.ids['p5'],self.ids['p6']})
        self.assertEqual(self.view['stats']['rotating'],2)
        self.assertEqual(self.people(lambda p:p['rotation_label']=='轮转' and not p['off_duty']),{self.ids['p5']})
        rows={p['id']:p for p in self.view['data']['people']}
        self.assertEqual(rows[self.ids['p7']]['rotation_label'],'待安排')
        self.assertEqual(rows[self.ids['p8']]['rotation_label'],'到期待处理')
        self.assertEqual(rows[self.ids['p9']]['rotation_label'],'')
        self.assertEqual(rows[self.ids['p9']]['current_department'],self.ids['a'])
        earlier={p['id']:p for p in self.store.view('2026-11-15')['data']['people']}
        self.assertEqual(earlier[self.ids['p9']]['current_department'],self.ids['b'])
    def test_A11_A13_departments_scope_and_study(self):
        self.assertEqual(self.view['stats']['departments'],2)
        self.assertEqual(self.view['stats']['department_children'],1)
        dep=next(d for d in self.view['data']['departments'] if d['id']==self.ids['a'])
        self.assertEqual((dep['people_count'],dep['on_duty_count'],dep['off_duty_count']),(6,3,3))
        self.assertEqual(set(dep['study_person_ids']),{self.ids['p1']})
        self.assertEqual(dep['study_count'],1)
    @unittest.expectedFailure
    def test_A14_D1_exclude_disabled_wards(self):
        """DISCREPANCIES D1: expected total is 12, not the current 19."""
        self.assertEqual(self.view['stats']['beds'],12)
    @unittest.expectedFailure
    def test_A17_D1_department_beds_exclude_disabled(self):
        """DISCREPANCIES D1: expected root A beds is 6, not current 13."""
        dep=next(d for d in self.view['data']['departments'] if d['id']==self.ids['a'])
        self.assertEqual(dep['bed_count'],6)
    def test_A15_approved_independent(self):self.assertEqual(self.view['stats']['approved'],10)
    def test_A16_difference_is_not_empty_beds(self):
        # Conditional display formula: no separate vacancy field exists.
        self.assertEqual(self.view['stats']['approved'],10)
        self.assertNotIn('empty_beds',self.view['stats'])
        self.assertNotIn('occupancy',self.view['stats'])
    def test_fixed_clock_is_local_plus_eight(self):
        from medical_admin import db
        with fixed_clock():
            self.assertEqual(db.date.today().isoformat(),'2026-11-16')
            self.assertEqual(db.datetime.now().isoformat(),'2026-11-16T12:00:00')
    def test_A21_A22_returning_unique(self):
        self.assertEqual(self.view['stats']['returning'],2)
        self.assertEqual(self.view['stats']['overdue'],1)
        rows={p['id']:p for p in self.view['data']['people']}
        self.assertEqual(rows[self.ids['p1']]['return_expected'],'2026-11-20')
        self.assertEqual(rows[self.ids['p4']]['return_expected'],'')
    def test_A34_same_name_attachment_versions_and_bytes(self):
        files=Office(self.store).read()['files']
        self.assertEqual(len(files),3)
        self.assertEqual(len({f['id'] for f in files}),3)
        self.assertEqual(sum(f['name']=='合成通知.txt' for f in files),2)
        self.assertEqual(sum(f['size'] for f in files),len(b'synthetic version one')+len(b'synthetic version two')+len(b'synthetic department material'))
    def test_zero_denominators(self):
        with tempfile.TemporaryDirectory() as folder:
            stats=Store(Path(folder)/'empty.sqlite3').view('2026-11-16')['stats']
            self.assertEqual(sum(stats[k] for k in ['people','off_duty','beds','approved']),0)
    def test_fixture_reproducible_ids(self):
        with tempfile.TemporaryDirectory() as folder:
            _,ids=build(Path(folder)/'repeat')
            self.assertEqual(ids,self.ids)
