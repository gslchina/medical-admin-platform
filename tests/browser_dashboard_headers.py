"""Confirmed dashboard heading design; synthetic temporary records only."""
import sys
import unittest
from pathlib import Path
from datetime import date,timedelta
sys.path.insert(0,str(Path(__file__).resolve().parent))
from browser_workflow import WorkflowBrowser
from playwright.sync_api import expect

class DashboardHeaders(unittest.TestCase):
    setUpClass=classmethod(WorkflowBrowser.setUpClass.__func__)
    tearDownClass=classmethod(WorkflowBrowser.tearDownClass.__func__)
    setUp=WorkflowBrowser.setUp
    tearDown=WorkflowBrowser.tearDown
    save=WorkflowBrowser.save
    seed_beds=WorkflowBrowser.seed_beds
    quick_contacts=WorkflowBrowser.quick_contacts

    def test_dashboard_headings_counts_and_scope(self):
        self.seed_beds()
        self.save('settings',dict(name='合成核定床位',approved_beds=447),self.old)
        self.save('people',dict(employee_no='H001',name='合成缺职称人员',category='医技',department=self.a,position='无',status='在职'),self.old)
        self.page.reload()
        expect(self.page.locator('#breadcrumb')).not_to_be_visible()
        expect(self.page.locator('#page-subtitle')).to_have_count(0)
        expect(self.page.locator('#page-title')).to_have_text('全院总览')
        expect(self.page.locator('.duty-stat [data-show-off-duty]')).to_have_count(0)
        expect(self.page.locator('.workspace-stats [data-show-off-duty]')).to_have_count(1)
        self.page.locator('[data-show-off-duty]').click()
        expect(self.page.locator('#utility')).to_be_visible()
        self.page.locator('#utility [data-close]').click()
        expect(self.page.locator('.approved-number')).to_have_text('447')
        self.assertEqual(self.page.locator('.approved-number').evaluate('(e)=>getComputedStyle(e).color'),'rgb(185, 28, 28)')
        self.assertEqual(self.page.locator('.approved-value small').evaluate('(e)=>getComputedStyle(e).color'),'rgb(82, 98, 122)')
        expect(self.page.locator('.composition-header')).not_to_contain_text('在职人员')
        expect(self.page.locator('.composition-total .dashboard-count')).to_have_text('2人')
        expect(self.page.locator('.cockpit-secondary h3')).to_have_text(['职称结构','床位资源','近期人员安排'])
        expect(self.page.locator('.cockpit-secondary .dashboard-card-header').nth(0).locator('.dashboard-count')).to_have_text('1人')
        expect(self.page.locator('.cockpit-secondary .dashboard-card-header').nth(1).locator('.dashboard-count')).to_have_text('7张')
        expect(self.page.locator('.cockpit-secondary').first).to_contain_text('1 人未录入职称')
        expect(self.page.locator('.cockpit-plans .dashboard-count small')).to_have_text(['人','人','人'])
        expect(self.page.locator('.cockpit-plans')).to_contain_text('未来 30 天')
        self.page.locator('#nav a[href="#contacts"]').click()
        expect(self.page.locator('#page-title')).to_have_text('院内通讯录')
        expect(self.page.locator('#nav [aria-current="page"]')).to_have_text('院内通讯录')
        expect(self.page.locator('#breadcrumb')).not_to_be_visible()
        expect(self.page.locator('#page-subtitle')).to_have_count(0)

    def test_responsive_header_geometry_and_synthetic_screenshots(self):
        changes=[dict(entity='people',effective=self.old,data=dict(employee_no=f'HD{i:03}',name=f'合成示例人员{i:03}',category='医生' if i<207 else '医技',department=self.a,position='无',status='在职',grade=['正高','副高','中级','初级','未定级'][i%5])) for i in range(318)]
        ids=self.store.apply(changes)['ids']
        for person in ids[:2]:
            self.save('activities',dict(person=person,kind='请假',start=self.now,end=(date.fromisoformat(self.now)+timedelta(days=10)).isoformat(),destination='合成请假',off_duty='脱岗',status='有效'),self.old)
        self.save('settings',dict(name='合成核定床位',approved_beds=447),self.old)
        self.save('buildings',dict(name='合成示例楼',floors=3,status='启用'),self.old)
        ward=self.save('wards',dict(name='合成示例病区',building='合成示例楼',floor='2',count_mode='数量台账',status='启用'),self.old)
        self.save('allocations',dict(ward=ward,department=self.a,count=618),self.old)
        self.page.reload()
        output=Path(__file__).resolve().parents[1]/'docs/reviews/dashboard-headings-20261113'
        output.mkdir(parents=True,exist_ok=True)
        for width in (1920,1440,1024,768,390):
            self.page.set_viewport_size(dict(width=width,height=1080 if width>=1440 else 1000))
            self.page.locator('.composition-portraits img').evaluate('(img)=>img.decode()')
            headers=self.page.locator('.dashboard-card-header')
            expect(headers).to_have_count(5)
            metrics=headers.evaluate_all('''es=>es.map(e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e),h=e.querySelector('h3'),p=e.closest('.panel').getBoundingClientRect();return {y:r.y,bottom:r.bottom,height:r.height,width:r.width,cardWidth:p.width,font:getComputedStyle(h).fontSize,weight:getComputedStyle(h).fontWeight,line:s.borderBottomWidth,color:s.borderBottomColor,padding:s.paddingLeft}})''')
            # A3.1, main pair and lower panels. The phone chart tools wrap onto a second line.
            title,inset,ring_size={1920:(20,26,32),1440:(19,22,32),1024:(18,16,18),
                                   768:(18,18,18),390:(16,14,16)}[width]
            for index,m in enumerate(metrics):
                height=(88 if index==0 else 52) if width==390 else 60
                self.assertAlmostEqual(m['height'],height,delta=1)
                self.assertAlmostEqual(m['width'],m['cardWidth']-2,delta=1)
                self.assertEqual((m['font'],m['weight'],m['line'],m['padding']),
                                 (f'{title}px','650','0px',f'{inset}px'))
                self.assertEqual(headers.nth(index).evaluate('(e)=>getComputedStyle(e).paddingRight'),f'{inset}px')
            if width>1000:self.assertAlmostEqual(metrics[0]['bottom'],metrics[1]['bottom'],delta=1)
            if width>1200:
                self.assertLessEqual(max(m['bottom'] for m in metrics[2:])-min(m['bottom'] for m in metrics[2:]),1)
            quick=self.page.locator('[data-cockpit-contacts]')
            q=quick.bounding_box()
            search=self.page.locator('.quick-search').bounding_box()
            if width==390:
                self.assertLessEqual(q['y']+q['height'],search['y'])
                self.assertEqual(q['width'],40)
            else:
                self.assertGreaterEqual(q['x'],search['x']+search['width'])
                self.assertAlmostEqual(q['y']+q['height']/2,search['y']+search['height']/2,delta=1)
            self.assertGreaterEqual(q['height'],44)
            expect(quick).to_have_accessible_name('快速联系')
            self.assertEqual(quick.evaluate('(e)=>[getComputedStyle(e).fontSize,getComputedStyle(e).fontWeight]'),
                             ['16px' if width==390 else '14px','500'])
            self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            self.assertTrue(headers.evaluate_all('(es)=>es.every(e=>e.scrollWidth<=e.clientWidth+1)'))
            for count in self.page.locator('.dashboard-count').all():
                if count.evaluate('(e)=>!!e.closest(".cockpit-grade-stat")'):continue
                ring=count.evaluate('(e)=>!!e.closest(".composition-total")')
                header=count.evaluate('(e)=>!!e.closest(".dashboard-card-header")')
                size=ring_size if ring else 18 if header else 22
                self.assertEqual(count.locator('strong').evaluate('(e)=>getComputedStyle(e).fontSize'),f'{size}px')
                overdue=count.evaluate('(e)=>e.closest("button")?.dataset.cockpitActivity==="overdue"')
                color='rgb(15, 23, 42)' if header or ring else 'rgb(185, 28, 28)' if overdue else 'rgb(29, 78, 216)'
                self.assertEqual(count.locator('strong').evaluate('(e)=>getComputedStyle(e).color'),color)
                self.assertEqual(count.locator('small').evaluate('(e)=>getComputedStyle(e).fontSize'),
                                 '12px' if ring and width<=1024 else '13px')
            self.assertTrue(self.page.locator('.cockpit-plans').evaluate('(e)=>e.scrollHeight<=e.clientHeight+1'))
            expect(self.page.locator('.composition-total .dashboard-count')).to_have_text('319人')
            self.page.screenshot(path=str(output/f'overview-{width}.png'),full_page=True)
        self.page.locator('[data-cockpit-mode=grades]').click()
        expect(self.page.locator('#cockpit-chart')).to_contain_text('正高')

if __name__=='__main__':unittest.main(defaultTest='DashboardHeaders')
