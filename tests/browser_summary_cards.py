"""Approved summary cards, using isolated synthetic data only."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from browser_workflow import WorkflowBrowser
from browser_dashboard_headers import DashboardHeaders
from playwright.sync_api import expect

class SummaryCards(unittest.TestCase):
    setUpClass=classmethod(WorkflowBrowser.setUpClass.__func__)
    tearDownClass=classmethod(WorkflowBrowser.tearDownClass.__func__)
    setUp=WorkflowBrowser.setUp
    tearDown=WorkflowBrowser.tearDown
    save=WorkflowBrowser.save
    record=WorkflowBrowser.record

    def test_grade_numbers_percentages_and_list_actions(self):
        self.save('people',dict(employee_no='SUM01',name='合成返聘人员',category='医技',department=self.a,position='无',status='退休返聘',grade='正高'),self.old)
        self.save('people',dict(employee_no='SUM02',name='合成缺失人员',category='医生',department=self.a,position='无',status='在职'),self.old)
        self.page.reload()
        card=self.page.locator('.cockpit-grade-card')
        expect(card.locator('[data-cockpit-grade]')).to_have_count(5)
        expect(card.locator('[data-cockpit-grade=正高]')).to_contain_text('50.0%')
        expect(card.locator('[data-cockpit-grade=副高]')).to_contain_text('50.0%')
        expect(card).to_contain_text('另 1 人未录入职称')
        expect(card.locator('.cockpit-mini-track')).to_have_count(0)
        card.locator('[data-cockpit-grade=正高]').click()
        expect(self.page.locator('#utility-content')).to_contain_text('合成返聘人员')
        expect(self.page.locator('#utility-content')).not_to_contain_text('合成缺失人员')
        self.page.locator('#utility [data-close]').click()
        expect(card.locator('[data-cockpit-people-list]')).to_have_count(0)

    def test_bed_top_five_full_list_hierarchy_mobile_and_other(self):
        self.save('buildings',dict(name='合成床位楼',floors=2,status='启用'),self.old)
        ward=self.save('wards',dict(name='合成床位病区',building='合成床位楼',floor='1',count_mode='数量台账',status='启用'),self.old)
        for department,count in [(self.a,100),(self.b,80)]:self.save('allocations',dict(ward=ward,department=department,count=count),self.old)
        for i,count in enumerate((60,50,40,30,20,10)):
            d=self.save('departments',dict(name=f'合成科室{i}',category='临床',status='启用'),self.old)
            self.save('allocations',dict(ward=ward,department=d,count=count),self.old)
        child=self.save('departments',dict(name='合成二级组',category='临床',parent=self.a,status='启用'),self.old)
        functional=self.save('departments',dict(name='合成其他部门',category='职能',status='启用'),self.old)
        for department,count in [(child,30),('__mobile__',10),(functional,20)]:self.save('allocations',dict(ward=ward,department=department,count=count),self.old)
        self.page.reload()
        card=self.page.locator('.cockpit-bed-card')
        expect(card.locator('.dashboard-card-header .dashboard-count')).to_have_text('450张')
        expect(card.locator('tbody tr')).to_have_count(10)
        self.assertTrue(card.locator('.panel-body').evaluate('(e)=>e.scrollHeight<=e.clientHeight+1'))
        expect(card.locator('tbody tr').first).to_contain_text('内科')
        expect(card.locator('tbody tr').first).to_contain_text('130')
        expect(card.locator('tbody tr').first).to_contain_text('28.9%')
        expect(card).not_to_contain_text('合成二级组')
        card.locator('[data-overview-people=beds]').first.click()
        expect(self.page.locator('#utility-title')).to_contain_text('开放床位')
        self.page.locator('#utility [data-close]').click()
        expect(card.locator('[data-cockpit-all-beds]')).to_have_count(0)
        rows=card.locator('.bed-resource-table tbody tr')
        expect(rows).to_have_count(10)
        self.assertEqual(sum(map(int,rows.locator('[data-bed-resource-count]').all_text_contents())),450)
        expect(card).to_contain_text('机动床位')
        expect(card).to_contain_text('其他归属')
        card.locator('[data-cockpit-bed-summary]').first.click()
        expect(self.page.locator('#utility')).not_to_be_visible()
        expect(self.page.locator('#bed-summary')).to_be_visible()

    def test_empty_values_are_zero_and_do_not_scroll_cards(self):
        self.save('people',dict(self.record(),status='离职'),self.now,self.person)
        self.page.reload()
        expect(self.page.locator('.cockpit-grade-stat .grade-percentage')).to_have_text(['0.0%']*5)
        expect(self.page.locator('.cockpit-bed-card')).to_contain_text('暂无开放床位')
        expect(self.page.locator('.cockpit-secondary')).not_to_contain_text('NaN')
        for width in (1440,1024,390):
            self.page.set_viewport_size(dict(width=width,height=1000))
            self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            self.assertTrue(self.page.locator('.cockpit-summary-card > .panel-body').evaluate_all('(es)=>es.every(e=>e.scrollHeight<=e.clientHeight+1&&e.scrollWidth<=e.clientWidth+1)'))

    def test_large_grade_numbers_fit_compact_columns(self):
        self.page.set_viewport_size(dict(width=1024,height=1000))
        # Synthetic in-memory view isolates typography without writing thousands of records.
        self.page.evaluate('''()=>{
            const sample=state.data.people[0];
            const ids=Array.from({length:99999},(_,i)=>'synthetic-large-'+i);
            state.data.people=ids.map((id,i)=>({...sample,id,employee_no:String(i),grade:'正高'}));
            Object.assign(state.stats,{people:ids.length,doctors:ids.length,technicians:0});
            const p=state.medical_metrics.people,group={ids,count:ids.length};
            Object.assign(p,{employed:group,on_duty:group,doctors:group,technicians:{count:0,ids:[]}});
            for(const grade of Object.keys(p.grades))p.grades[grade]={count:0,ids:[]};
            p.grades['正高']=group;
            departmentWorkspace.render();
        }''')
        first=self.page.locator('.cockpit-grade-stat').first
        expect(first.locator('strong')).to_have_text('99999')
        self.assertTrue(first.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'))
        self.assertTrue(self.page.locator('.cockpit-grade-card').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'))

    def test_five_width_screenshots_and_footer_alignment(self):
        DashboardHeaders.test_responsive_header_geometry_and_synthetic_screenshots(self)
        allocation=next(iter(self.store.current(self.now)['allocations'].values()))
        allocation_id=next(iter(self.store.current(self.now)['allocations']))
        self.save('allocations',dict(allocation,count=141),self.old,allocation_id)
        self.save('allocations',dict(ward=allocation['ward'],department=self.b,count=100),self.old)
        for name,count in [(f'合成科室{i+1}',n) for i,n in enumerate((77,72,65,40,34,30,23,14,12,6,2,2))]:
            d=self.save('departments',dict(name=name,category='临床',status='启用'),self.old)
            self.save('allocations',dict(ward=allocation['ward'],department=d,count=count),self.old)
        self.page.reload()
        output=Path(__file__).resolve().parents[1]/'docs/reviews/summary-cards-20261113'
        output.mkdir(parents=True,exist_ok=True)
        self.page.locator('[data-cockpit-mode=staff]').click()
        for width in (1920,1440,1024,768,390):
            self.page.set_viewport_size(dict(width=width,height=1080 if width>=1440 else 1000))
            self.assertTrue(self.page.locator('.cockpit-summary-card > .panel-body').evaluate_all('(es)=>es.every(e=>e.scrollHeight<=e.clientHeight+1&&e.scrollWidth<=e.clientWidth+1)'))
            expect(self.page.locator('.cockpit-card-footer')).to_have_count(0)
            for body in self.page.locator('.cockpit-secondary > .panel > .panel-body').all():
                expected={1920:'26px',1440:'22px',1024:'16px',768:'18px',390:'14px'}[width]
                self.assertEqual(body.evaluate('(e)=>getComputedStyle(e).paddingLeft'),expected)
                self.assertEqual(body.evaluate('(e)=>getComputedStyle(e).paddingRight'),expected)
            if width>=1440:
                insets=self.page.evaluate("""()=>['.cockpit-grade-card .grade-name','.cockpit-bed-card th','.cockpit-plans button > span:first-child'].map(q=>{const e=document.querySelector(q),r=document.createRange();r.selectNodeContents(e);return r.getBoundingClientRect().left-e.closest('section').getBoundingClientRect().left})""")
                self.assertLessEqual(max(insets)-min(insets),12)

            self.assertTrue(self.page.locator('.bed-resource-table th:nth-child(2),.bed-resource-count').evaluate_all('(es)=>es.every(e=>getComputedStyle(e).textAlign==="center")'))
            if width>600:
                self.assertEqual(self.page.locator('.bed-resource-columns').evaluate('(e)=>getComputedStyle(e).columnGap'),
                                 {1920:'46px',1440:'28px',1024:'48px',768:'48px'}[width])

            if width>=1440:
                cards=self.page.locator('.cockpit-secondary > section').all()
                self.assertGreater(cards[1].bounding_box()['width'],cards[0].bounding_box()['width'])
                self.assertGreater(cards[0].bounding_box()['width'],cards[2].bounding_box()['width'])
            expect(self.page.locator('.bed-resource-columns tbody tr')).to_have_count(14)
            self.page.evaluate('document.activeElement.blur()')
            self.page.mouse.move(0,0)
            self.page.screenshot(path=str(output/f'overview-{width}.png'),full_page=True)
            if width in (1440,390):self.page.locator('.cockpit-secondary').screenshot(path=str(output/f'cards-{width}.png'))

if __name__=='__main__':unittest.main(defaultTest='SummaryCards')
