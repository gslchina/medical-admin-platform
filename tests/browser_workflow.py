"""Isolated real-browser workflow regressions; never opens production data."""
import io
import os
import sys
import tempfile
import threading
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright, expect
from medical_admin.db import Store
from medical_admin.server import Server


class WorkflowBrowser(unittest.TestCase):
    A3_LINKS = [
        ('全院总览','dashboard'), ('日常办公','office'),
        ('人员管理','data/people'), ('业务培训','people/training'),
        ('会诊管理','consultations'), ('医疗技术管理','technology'),
        ('病历质控','quality'), ('科室管理','departments'),
        ('病区与床位','beds/workspace'), ('院内通讯录','contacts'), ('数据管理','data'),
    ]

    def assert_primary_navigation(self):
        links=self.page.locator('.app-header #nav a')
        expect(links).to_have_count(11)
        expect(links).to_have_text([label for label,_ in self.A3_LINKS])
        self.assertEqual(links.evaluate_all("es=>es.map(e=>e.getAttribute('href'))"),
                         ['#'+route for _,route in self.A3_LINKS])
        expect(self.page.locator('#nav .nav-title')).to_have_text(['人员与培养','医政管理','医疗质量与安全','科室与资源'])
        expect(self.page.locator('#nav .nav-title:is(a,button,[tabindex])')).to_have_count(0)
        expect(self.page.locator('#nav a[aria-current="page"]')).to_have_count(1)
    def test_cockpit_axis_and_composition_labels_use_available_width(self):
        self.store.apply([dict(entity='people',data=dict(employee_no=f'FIT{i}',name=f'合成标签医技{i}',category='医技',department=self.a,status='在职',grade='中级'),effective=self.old) for i in range(3)])
        self.page.reload()
        ring=self.page.locator('.composition-ring')
        expect(ring).to_be_visible()
        for width in (1440,1920,1024,390):
            self.page.set_viewport_size(dict(width=width,height=900))
            self.page.wait_for_timeout(100)
            geometry=self.page.evaluate('''()=>{const track=document.querySelector('.cockpit-track').getBoundingClientRect(),axis=document.querySelector('.cockpit-axis > div').getBoundingClientRect();return {track:track.width,axis:axis.width,x:track.x,axisX:axis.x}}''')
            self.assertAlmostEqual(geometry['track'],geometry['axis'],delta=1)
            self.assertAlmostEqual(geometry['x'],geometry['axisX'],delta=1)
            layout=self.page.locator('.composition-bar').evaluate('''bar=>{
                const bounds=s=>bar.querySelector(s).getBoundingClientRect();
                const ring=bounds('.composition-ring'),values=bounds('.composition-values');
                const duty=bounds('.composition-duty-chart > button'),image=bounds('.composition-portraits img');
                const fits=[...bar.querySelectorAll('.composition-readout > *')].every(e=>{
                    const box=e.getBoundingClientRect(),row=e.closest('.composition-values > span').getBoundingClientRect();
                    return box.left>=row.left-1&&box.right<=row.right+1;
                });
                return {fits,square:ring.width-ring.height,
                    ordered:ring.right<=values.left+1 && Math.max(ring.bottom,values.bottom)<=image.top+1
                        && duty.right<=image.left+1 && image.width>0 && image.height>0};
            }''')
            self.assertTrue(layout['fits'])
            self.assertAlmostEqual(layout['square'],0,delta=1)
            if width>=1440:self.assertTrue(layout['ordered'])
        self.page.set_viewport_size(dict(width=1440,height=900))
        self.store.apply([dict(entity='people',data=dict(employee_no=f'DFIT{i}',name=f'合成标签医生{i}',category='医生',department=self.a,status='在职',grade='中级'),effective=self.old) for i in range(8)])
        self.page.reload()
        expect(self.page.locator('.composition-values')).to_contain_text('75.0%')
        self.assertEqual(ring.evaluate("(e)=>e.style.getPropertyValue('--composition-share')"),'75%')
        self.assertTrue(ring.evaluate("(e)=>getComputedStyle(e).backgroundImage.startsWith('conic-gradient(')"))

    def test_cockpit_visual_match_layout_and_navigation(self):
        self.save('people',dict(employee_no='V001',name='视觉回归医技',category='医技',department=self.a,status='退休返聘',grade='中级'),self.old)
        self.seed_beds()
        self.page.reload()
        metrics=self.page.locator('.workspace-stats > .stat')
        expect(metrics).to_have_count(5)
        self.assertAlmostEqual(self.page.locator('.workspace-stats').bounding_box()['height'],118,delta=1)
        self.assertEqual(self.page.locator('.app-header').bounding_box()['width'],218)
        expect(self.page.locator('.quick-search h3')).to_have_text('全局搜索')
        self.assertEqual(self.page.locator('#global-search').evaluate('(e)=>getComputedStyle(e).fontSize'),'14px')
        self.assertTrue(metrics.evaluate_all('''cards=>cards.every(card=>{
            const label=card.querySelector('.stat-label').getBoundingClientRect();
            const number=card.querySelector('strong').getBoundingClientRect();
            return Math.abs(label.left-number.left)<=1 && label.bottom<=number.top+1;
        })'''))
        expect(self.page.locator('.metric-icon')).to_have_count(5)
        self.page.locator(f'[data-cockpit-select="{self.b}"]').click()
        name=self.page.locator('[aria-pressed=true] > .cockpit-chart-name')
        self.assertEqual(name.evaluate('(e)=>[getComputedStyle(e).color,getComputedStyle(e.parentNode).backgroundColor]'),
                         ['rgb(29, 78, 216)','rgb(239, 246, 255)'])
        self.page.locator('[data-cockpit-clear]').click()
        output=ROOT/'docs/reviews/dashboard-visual-match-20261112'
        output.mkdir(parents=True,exist_ok=True)
        for width in (1920,1440,1024,768,390):
            self.page.set_viewport_size(dict(width=width,height=1080 if width>=1440 else 900))
            self.page.locator('.composition-portraits img').evaluate('(img)=>img.decode()')
            self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            self.assertTrue(metrics.evaluate_all('(es)=>es.every(e=>e.scrollHeight<=e.clientHeight+1)'))
            self.page.screenshot(path=str(output/f'overview-{width}.png'),full_page=True)
        self.page.locator('[data-cockpit-menu]').click()
        self.assert_primary_navigation()
        self.page.locator('#nav a').first.focus()
        self.page.keyboard.press('Escape')
        expect(self.page.locator('.app-header')).not_to_be_visible()
        expect(self.page.locator('[data-cockpit-menu]')).to_be_focused()
        self.page.locator('[data-cockpit-menu]').click()
        self.page.locator('#nav a[href="#contacts"]').click()
        self.assertNotIn('dashboard-layout',self.page.locator('body').get_attribute('class'))
        expect(self.page.locator('#nav a[href="#contacts"]')).to_have_class('active')

    def test_cockpit_visual_match_long_names_extreme_and_empty(self):
        long_name='合成超长名称临床科室用于检查图表标签截断和完整明细入口'
        dep=self.save('departments',dict(name=long_name,category='临床',status='启用'),self.old)
        self.store.apply([dict(entity='people',data=dict(employee_no=f'VIS{i:03}',name=f'合成规模人员{i}',category='医生',department=dep,status='在职',grade='中级'),effective=self.old) for i in range(83)])
        self.save('people',dict(employee_no='VIS900',name='合成医技',category='医技',department=dep,status='退休返聘',grade='副高'),self.old)
        self.page.reload()
        ring=self.page.locator('.composition-ring')
        share=ring.evaluate("(e)=>e.style.getPropertyValue('--composition-share')")
        self.assertAlmostEqual(float(share.rstrip('%')),84/85*100,places=3)
        button=self.page.locator(f'[data-cockpit-select="{dep}"]')
        self.assertIn(long_name,button.get_attribute('aria-label'))
        button.click()
        expect(self.page.locator('#cockpit-selection h3')).to_have_text(long_name)
        self.page.locator('[data-cockpit-clear]').click()
        output=ROOT/'docs/reviews/dashboard-visual-match-20261112'
        output.mkdir(parents=True,exist_ok=True)
        for width in (1440,720,390):
            self.page.set_viewport_size(dict(width=width,height=900))
            self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            expect(self.page.locator('.composition-values')).to_contain_text('84')
            self.page.screenshot(path=str(output/f'long-extreme-{width}.png'),full_page=True)
        self.asof((date.today()-timedelta(days=91)).isoformat())
        expect(self.page.locator('#cockpit-chart')).to_contain_text('暂无匹配的启用科室')
        expect(self.page.locator('.composition-total')).to_have_text('0人')
        expect(ring).to_have_css('background-image','none')
        expect(self.page.locator('.composition-bar')).to_have_attribute('aria-label','医生 0 人，占 0.0%；医技 0 人，占 0.0%')
        self.assertNotIn('NaN',self.page.locator('#content').inner_text())
        self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))

    def test_cockpit_illustration_fills_right_column_and_keeps_contact_dialog(self):
        expect(self.page.locator('.cockpit-inline-contacts')).to_have_count(0)
        boxes=self.page.evaluate("""()=>{const a=document.querySelector('.overview-departments').getBoundingClientRect(),b=document.querySelector('#cockpit-selection').getBoundingClientRect();return {left:a.bottom,right:b.bottom,leftTop:a.top,rightTop:b.top}}""")
        self.assertAlmostEqual(boxes['left'],boxes['right'],delta=1)
        self.assertAlmostEqual(boxes['leftTop'],boxes['rightTop'],delta=1)
        self.page.locator('.composition-portraits img').evaluate('(img)=>img.decode()')
        self.assertTrue(self.page.locator('.composition-portraits img').evaluate('(img)=>img.naturalWidth>0'))
        self.quick_contacts()
        expect(self.page.locator('#quick-contact-search')).to_be_visible()

    def test_cockpit_composition_ratio_and_rehired_list(self):
        self.save('people',dict(employee_no='R900',name='合成返聘医技',category='医技',department=self.a,status='退休返聘',grade='中级'),self.old)
        self.page.reload()
        expect(self.page.locator('.composition-values')).to_contain_text('50.0%')
        ring=self.page.locator('.composition-ring')
        self.assertEqual(ring.evaluate("(e)=>e.style.getPropertyValue('--composition-share')"),'50%')
        self.page.emulate_media(reduced_motion='reduce')
        self.page.reload()
        self.assertEqual(ring.evaluate('(e)=>e.getAnimations().length'),0)
        self.page.locator('[data-cockpit-rehired]').click()
        expect(self.page.locator('#utility-content')).to_contain_text('合成返聘医技')
        expect(self.page.locator('#utility-content')).not_to_contain_text('测试医生')
        self.page.locator('#utility [data-close]').click()
        output=Path(tempfile.gettempdir())/'medical-composition-review'
        output.mkdir(exist_ok=True)
        for width in (1440,1024,768,390):
            self.page.set_viewport_size(dict(width=width,height=900))
            self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            self.page.screenshot(path=str(output/f'composition-{width}.png'),full_page=True)

    def test_cockpit_equal_gaps_independent_stats_and_three_two_alignment(self):
        boxes=self.page.evaluate('''()=>{
            const box=s=>{const r=document.querySelector(s).getBoundingClientRect();return {x:r.x,y:r.y,right:r.right,bottom:r.bottom,w:r.width,h:r.height};};
            const cards=[...document.querySelectorAll('.workspace-stats > .stat')].map(e=>{
                const r=e.getBoundingClientRect(),style=getComputedStyle(e);
                return {x:r.x,right:r.right,h:r.height,background:style.backgroundColor,
                        line:getComputedStyle(e,'::before').borderLeft};
            });
            const band=getComputedStyle(document.querySelector('.workspace-stats'));
            return {search:box('.quick-search'),bar:box('.topbar'),stats:box('.workspace-stats'),cards,
                backdrop:[band.backgroundColor,band.borderTop,band.borderRadius],
                away:getComputedStyle(document.querySelector('.away-stat strong')).color,
                main:box('.cockpit-principal'),left:box('.overview-departments'),right:box('#cockpit-selection'),
                secondary:box('.cockpit-secondary'),
                lower:[...document.querySelectorAll('.cockpit-secondary > section')].map(e=>{
                    const r=e.getBoundingClientRect();return {x:r.x,right:r.right};
                }),ring:box('.composition-ring')};
        }''')
        self.assertEqual(len(boxes['cards']),5)
        for prev,card in zip(boxes['cards'],boxes['cards'][1:]):
            self.assertAlmostEqual(card['x'],prev['right'],delta=1)
            self.assertEqual(card['line'],'1px solid rgb(226, 232, 240)')
        self.assertLessEqual(boxes['search']['bottom'],boxes['bar']['bottom'])
        self.assertAlmostEqual(boxes['stats']['y']-boxes['bar']['bottom'],76,delta=1)
        self.assertAlmostEqual(boxes['main']['y']-boxes['stats']['bottom'],16,delta=1)
        self.assertAlmostEqual(boxes['secondary']['y']-boxes['main']['bottom'],16,delta=1)
        self.assertAlmostEqual(boxes['left']['x'],boxes['stats']['x'],delta=1)
        self.assertAlmostEqual(boxes['right']['right'],boxes['stats']['right'],delta=1)
        self.assertAlmostEqual(boxes['left']['w'],1.47*boxes['right']['w'],delta=1)
        self.assertAlmostEqual(boxes['right']['x']-boxes['left']['right'],16,delta=1)
        self.assertAlmostEqual(boxes['lower'][1]['x']-boxes['lower'][0]['right'],16,delta=1)
        self.assertLess(max(c['h'] for c in boxes['cards'])-min(c['h'] for c in boxes['cards']),1)
        self.assertEqual(boxes['backdrop'],['rgb(255, 255, 255)','1px solid rgb(226, 232, 240)','12px'])
        self.assertTrue(all(c['background']=='rgba(0, 0, 0, 0)' for c in boxes['cards']))
        self.assertEqual(boxes['away'],'rgb(146, 64, 14)')
        self.assertAlmostEqual(boxes['ring']['w'],183,delta=1)
        self.assertAlmostEqual(boxes['ring']['w'],boxes['ring']['h'],delta=1)

    def test_cockpit_missing_grades_are_not_chart_categories(self):
        self.save('people',dict(self.record(),grade=''),self.now,self.person)
        self.page.reload()
        expect(self.page.locator('[data-cockpit-grade="待补充"]')).to_have_count(0)
        expect(self.page.locator('.cockpit-secondary > section').first).to_contain_text('1 人未录入职称')
        self.page.locator('[data-cockpit-mode=grades]').click()
        expect(self.page.locator('.cockpit-legend')).not_to_contain_text('待补充')
        row=self.page.locator(f'[data-cockpit-select="{self.b}"]')
        expect(row).to_have_attribute('title','正高 0 人，副高 0 人，中级 0 人，初级 0 人，未定级 0 人；另 1 人未录入职称')
        expect(self.page.locator('#cockpit-chart')).not_to_contain_text('NaN')

    def test_cockpit_fixed_cards_with_25_departments_and_filter(self):
        self.seed_beds()
        synthetic=[]
        for i in range(23):
            dep=self.save('departments',dict(name=f'合成科室{i:02d}',category='医技' if i%3==0 else '临床',status='启用'),self.old)
            self.save('allocations',dict(ward=self.w2,department=dep,count=i+1),self.old)
            synthetic.extend(dict(entity='people',data=dict(employee_no=f'D{i:02d}{j:02d}',name=f'合成人员{i:02d}{j:02d}',category='医生',department=dep,status='在职',grade='中级'),effective=self.old) for j in range(i%18+1))
        synthetic.extend(dict(entity='people',data=dict(employee_no=f'R{i:03d}',name=f'规模测试{i}',category='医生',department=self.a,status='在职',grade='中级'),effective=self.old) for i in range(84))
        self.store.apply(synthetic)
        self.page.reload()
        chart=self.page.locator('.overview-departments')
        side=self.page.locator('#cockpit-selection')
        self.assertLessEqual(chart.bounding_box()['height'],520)
        self.assertAlmostEqual(chart.bounding_box()['height'],side.bounding_box()['height'],delta=1)
        expect(self.page.locator('#cockpit-chart [data-cockpit-select]')).to_have_count(25)
        output=Path(tempfile.gettempdir())/'medical-cockpit-fixed-review'
        output.mkdir(exist_ok=True)
        for width,height in [(1440,1050),(1024,900),(768,1024),(390,844)]:
            self.page.set_viewport_size(dict(width=width,height=height))
            self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            self.page.screenshot(path=str(output/f'fixed-25-{width}.png'),full_page=True)
        self.page.set_viewport_size(dict(width=1440,height=1050))
        plot=self.page.locator('.cockpit-bars')
        self.assertTrue(plot.evaluate('(e)=>e.scrollHeight>e.clientHeight'))
        axis=self.page.locator('.cockpit-axis').inner_text()
        plot.evaluate('(e)=>e.scrollTop=e.scrollHeight')
        self.assertEqual(self.page.locator('.cockpit-axis').inner_text(),axis)
        self.page.locator('#cockpit-category').select_option('医技')
        expect(self.page.locator('#cockpit-chart [data-cockpit-select]')).to_have_count(8)
        expect(self.page.locator('#cockpit-dept-count')).to_contain_text('8 个一级')
        self.page.locator('#cockpit-category').select_option('')
        self.page.locator('[data-cockpit-mode=grades]').click()
        expect(self.page.locator('.cockpit-legend')).not_to_contain_text('待补充')
        expect(self.page.locator('[data-cockpit-grade="待补充"]')).to_have_count(0)
        measurements = {}
        for width in (1920, 1440, 1280, 1024):
            self.page.set_viewport_size(dict(width=width, height=1050))
            measurements[width] = self.page.locator('.cockpit-secondary > section').evaluate_all('''cards => cards.map(card => {
                const body = card.querySelector(':scope > .panel-body');
                const cardBottom = card.getBoundingClientRect().bottom;
                const contentBottom = body.lastElementChild.getBoundingClientRect().bottom;
                // Count all visible clearance, including bottom padding; subtract no padding.
                return {name: card.querySelector('h3').textContent, clearance: cardBottom - contentBottom,
                    contentBottom, cardBottom, cardScroll: card.scrollHeight, cardClient: card.clientHeight,
                    bodyScroll: body.scrollHeight, bodyClient: body.clientHeight};
            })''')
        for width, cards in measurements.items():
            self.assertEqual(len(cards), 3, (width, cards))
            for card in cards:
                with self.subTest(width=width, card=card['name']):
                    self.assertLessEqual(card['clearance'], 40, measurements)
                    self.assertLessEqual(card['cardScroll'], card['cardClient'], card)
                    self.assertLessEqual(card['bodyScroll'], card['bodyClient'], card)
                    self.assertLessEqual(card['contentBottom'], card['cardBottom'], card)
        self.page.set_viewport_size(dict(width=390,height=844))
        self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))

    def test_cockpit_keyboard_sort_and_copy_feedback_inside_dialog(self):
        self.save('contacts',dict(name='驾驶舱复制回归',kind='公用',phone='6610',status='启用'),self.old)
        self.page.reload()
        self.page.locator('[data-cockpit-sort]').focus()
        self.page.keyboard.press('Enter')
        expect(self.page.locator('[data-cockpit-sort]')).to_be_focused()
        self.quick_contacts()
        self.page.evaluate("Object.defineProperty(navigator,'clipboard',{value:{writeText:async()=>{throw Error('unavailable')}}})")
        self.page.locator('#quick-contacts-dialog [data-quick-copy="6610"]').click()
        expect(self.page.locator('#quick-copy-status')).to_be_visible()
        expect(self.page.locator('#quick-copy-status')).to_contain_text('无法复制')

    def test_cockpit_charts_switch_select_and_keep_both_searches(self):
        self.seed_beds()
        self.save('contacts',dict(name='驾驶舱值班室',kind='公用',department=self.b,phone='6601',status='启用'),self.old)
        self.page.reload()
        expect(self.page.locator('[data-cockpit-mode=staff]')).to_have_attribute('aria-pressed','true')
        self.page.locator(f'[data-cockpit-select="{self.b}"]').click()
        expect(self.page.locator('#cockpit-selection')).to_contain_text('测试医生')
        self.page.locator('[data-cockpit-mode=grades]').click()
        expect(self.page.locator('#cockpit-chart')).to_contain_text('副高')
        self.page.locator('[data-cockpit-mode=beds]').click()
        expect(self.page.locator('#cockpit-chart')).to_contain_text('张')
        self.page.locator('#global-search').fill('测试医生')
        expect(self.page.locator('#global-results')).to_contain_text('测试医生')
        self.page.locator('[data-cockpit-contacts]').click()
        self.page.locator('#quick-contact-search').fill('6601')
        expect(self.page.locator('#quick-contact-list')).to_contain_text('驾驶舱值班室')
        self.page.locator('#quick-contacts-dialog [data-close]').click()
        self.page.locator('[data-cockpit-contacts]').click()
        expect(self.page.locator('#quick-contact-search')).to_have_value('6601')

    def test_cockpit_parent_scope_history_and_zero_mobile(self):
        child=self.save('departments',dict(name='驾驶舱二级组',parent=self.a,category='临床',status='启用'),self.old)
        self.save('people',dict(employee_no='0881',name='驾驶舱二级人员',category='医生',department=child,status='退休返聘',grade='正高',completed_date=self.old),self.old)
        self.page.reload()
        expect(self.page.locator('#cockpit-chart [data-cockpit-select]')).to_have_count(2)
        self.page.locator(f'[data-cockpit-expand="{self.a}"]').click()
        expect(self.page.locator(f'#cockpit-chart [data-cockpit-select="{child}"]')).to_be_visible()
        self.page.locator(f'[data-cockpit-select="{self.a}"]').click()
        expect(self.page.locator('#cockpit-selection')).to_contain_text('驾驶舱二级人员')
        self.asof(self.old)
        self.page.locator(f'[data-cockpit-select="{self.a}"]').click()
        expect(self.page.locator('#cockpit-selection')).to_contain_text('测试医生')
        self.page.locator('[data-cockpit-mode=beds]').click()
        expect(self.page.locator('#cockpit-chart')).not_to_contain_text('NaN')
        self.page.set_viewport_size(dict(width=390,height=844))
        self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
        self.page.locator('[data-cockpit-menu]').click()
        expect(self.page.locator('#nav a[href="#contacts"]')).to_be_visible()

    def test_off_duty_and_rotation_dialogs_share_person_row_layout(self):
        self.save('activities',dict(person=self.person,kind='外派',start=self.old,end=self.now,destination='合成外派',off_duty='脱岗',status='有效'),self.old)
        p=self.save('people',dict(employee_no='0701',name='合成轮转人员',category='医生',department='__unassigned__',position='科员',status='在职'),self.old)
        self.save('rotations',dict(person=p,department=self.b,start=self.old,end=self.now,status='有效'),self.old)
        self.page.reload()
        for width in [1440,390]:
            self.page.set_viewport_size(dict(width=width,height=1050 if width>600 else 844))
            layouts=[]
            for trigger,record in [('[data-show-off-duty]','activities'),('[data-show-on-duty-rotations]','rotations')]:
                self.page.locator(trigger).click()
                expect(self.page.locator('#utility .personnel-summary-intro')).to_have_count(1)
                row=self.page.locator('#utility .personnel-summary-row').first
                expect(row.locator('.personnel-summary-record')).to_have_count(1)
                expect(row.locator('.personnel-summary-heading button').last).to_have_text('人员详情')
                layouts.append(row.locator('.personnel-summary-heading').evaluate('(e)=>({display:getComputedStyle(e).display,gap:getComputedStyle(e).gap,padding:getComputedStyle(e.parentElement).padding})'))
                if record=='rotations':
                    expect(row).to_contain_text(self.old);expect(row).to_contain_text(self.now)
                row.locator(f'.personnel-summary-record [data-detail={record}]').click()
                expect(self.page.locator('#detail')).to_have_attribute('data-entity',record)
                self.page.locator('#detail [data-close]').click()
                self.assertTrue(self.page.locator('#utility').evaluate('(d)=>d.scrollWidth<=d.clientWidth'))
                self.page.locator('#utility [data-close]').click()
            self.assertEqual(layouts[0],layouts[1])

    def test_overview_hides_header_actions_and_shows_on_duty_rotations(self):
        for no,name in [('0601','合成在岗轮转'),('0602','合成脱岗轮转')]:
            person=self.save('people',dict(employee_no=no,name=name,category='医生',department='__unassigned__',status='在职'),self.old)
            self.save('rotations',dict(person=person,department=self.b,start=self.old,end=self.now,status='有效'),self.old)
            if no=='0602':
                self.save('activities',dict(person=person,kind='请假',start=self.old,end=self.now,destination='合成请假',off_duty='脱岗',status='有效'),self.old)
        self.page.reload()
        expect(self.page.locator('.overview-departments .panel-head [data-new=activities]')).to_have_count(0)
        expect(self.page.locator('.overview-departments .panel-head .export-link')).to_have_count(0)
        expect(self.page.locator('.duty-stat .stat-main strong')).to_contain_text('2')
        expect(self.page.locator('[data-show-on-duty-rotations] > span')).to_have_text(['在岗轮转','1人'])
        self.page.locator('[data-show-on-duty-rotations]').click()
        expect(self.page.locator('#utility-content')).to_contain_text('合成在岗轮转')
        expect(self.page.locator('#utility-content')).not_to_contain_text('合成脱岗轮转')
        self.page.locator('#utility [data-close]').click()
        self.page.locator('.duty-stat .stat-main').click()
        expect(self.page.locator('#list-table')).to_contain_text('合成在岗轮转')
        expect(self.page.locator('#list-table')).not_to_contain_text('合成脱岗轮转')

    def test_off_duty_dialog_refreshes_after_return_is_saved(self):
        self.save('activities',dict(person=self.person,kind='外派',start=self.old,end=self.now,destination='合成支援',off_duty='脱岗',status='有效'),self.old)
        self.page.reload();self.page.locator('[data-show-off-duty]').click()
        self.page.locator('[data-away-kind="外派"]').click()
        self.page.locator('#away-people [data-detail=activities]').click()
        self.page.locator('#detail [data-edit=activities]').click()
        self.field('returned').fill(self.now);self.submit()
        self.page.locator('#detail [data-close]').click()
        expect(self.page.locator('#away-people .away-person')).to_have_count(0)
        expect(self.page.locator('#utility-content')).to_contain_text('共 0 人')
        expect(self.page.locator('#away-people')).to_contain_text('暂无脱岗人员')

    def test_rehired_status_totals_filters_and_contacts(self):
        self.edit();self.field('status').select_option('退休返聘');self.submit()
        self.page.goto(self.url+'/#overview');self.page.reload()
        expect(self.page.locator('[data-cockpit-rehired]')).to_contain_text('其中退休返聘 1 人')
        self.page.locator('.workspace-stats [data-go="data/people/active"]').click()
        expect(self.page.locator('#list-table')).to_contain_text('测试医生')
        expect(self.page.locator('#list-table')).to_contain_text('退休返聘')
        self.page.goto(self.url+'/#contacts')
        expect(self.page.locator('#list-table')).to_contain_text('测试医生')

    def test_overview_off_duty_summary_full_types_and_mobile(self):
        for kind in ['外派','外派','进修','请假','培训']:
            self.save('activities',dict(person=self.person,kind=kind,start=self.old,end=self.old,destination='合成'+kind,off_duty='脱岗',status='有效'),self.old)
        self.page.reload();self.overview_table()
        cell=self.page.locator(f'[data-overview-people="off_duty"][data-department="{self.b}"]').locator('..')
        expect(cell).to_contain_text('另 2 类')
        self.page.locator(f'[data-overview-people="off_duty"][data-department="{self.b}"]').click()
        expect(self.page.locator('#utility-title')).to_contain_text('当前脱岗人员')
        expect(self.page.locator('[data-away-kind="外派"]')).to_contain_text('1')
        self.page.locator('[data-away-kind="外派"]').click()
        expect(self.page.locator('#away-people .away-person')).to_have_count(1)
        expect(self.page.locator('#away-people')).to_contain_text('合成外派')
        expect(self.page.locator('#away-people')).to_contain_text('到期未确认')
        self.page.set_viewport_size(dict(width=390,height=844))
        self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
        self.assertTrue(self.page.locator('#utility').evaluate('(d)=>d.scrollWidth<=d.clientWidth'))
        self.page.locator('#utility [data-close]').click()
        self.page.locator('[data-show-off-duty]').click()
        expect(self.page.locator('#utility-title')).to_contain_text('全院')

    def test_child_leader_picker_includes_parent_direct_staff_but_not_siblings(self):
        child=self.save('departments',dict(name='代管测试组',parent=self.a,category='临床',status='启用'),self.old)
        sibling=self.save('departments',dict(name='兄弟测试组',parent=self.a,category='临床',status='启用'),self.old)
        parent_person=self.save('people',dict(employee_no='0501',name='合成一级人员',category='医生',department=self.a,position='副主任',status='在职'),self.old)
        sibling_person=self.save('people',dict(employee_no='0502',name='合成兄弟人员',category='医生',department=sibling,status='在职'),self.old)
        self.page.goto(self.url+'/#departments');self.page.reload()
        expect(self.page.locator(f'[data-workspace-department="{self.a}"]')).to_be_visible()
        self.page.locator(f'[data-directory-toggle="{self.a}"]').click() if not self.page.locator(f'[data-workspace-department="{child}"]').is_visible() else None
        self.page.locator(f'[data-workspace-department="{child}"]').click()
        self.page.locator('#workspace-department [data-edit=departments]').click()
        expect(self.field('director').locator(f'option[value="{parent_person}"]')).to_have_count(1)
        expect(self.field('director').locator(f'option[value="{sibling_person}"]')).to_have_count(0)
        self.field('director').select_option(parent_person)
        self.page.locator('#editor button[type=submit]').click()
        self.page.locator('#edit-confirm-save').click()
        expect(self.page.locator('#editor')).not_to_be_visible()
        expect(self.page.locator('#workspace-department')).to_contain_text('合成一级人员（副主任）')
        self.assertEqual(self.store.current(self.now)['people'][parent_person]['department'],self.a)

    def test_leader_review_requires_confirmation_and_does_not_auto_assign_deputy(self):
        child=self.save('departments',dict(name='待核对组',parent=self.a,category='临床',status='启用'),self.old)
        for no,dep,role in [('0401',child,'组长'),('0402',self.a,'副主任'),('0403',child,'副主任')]:
            self.save('people',dict(employee_no=no,name='候选'+no,category='医生',department=dep,position=role,status='在职'),self.old)
        self.page.goto(self.url+'/#departments');self.page.reload()
        self.page.locator('[data-review-leaders]').click()
        self.page.locator('#leader-review-save').click()
        expect(self.page.locator('#leader-review-status')).to_contain_text('请先选择')
        expect(self.page.locator(f'[data-leader-choice="{child}"]')).to_be_enabled()
        self.page.locator('#leader-review-unique').click()
        expect(self.page.locator(f'[data-leader-choice="{child}"] option:checked')).to_contain_text('0401')
        expect(self.page.locator(f'[data-leader-choice="{self.a}"]')).to_have_value('')
        self.page.locator('#leader-review-save').click()
        expect(self.page.locator('#leader-review-save')).to_have_text('确认保存所选负责人')
        self.assertEqual(self.store.current(self.now)['departments'][child]['director'],'')
        self.page.locator(f'[data-leader-choice="{child}"]').select_option('')
        expect(self.page.locator('#leader-review-save')).to_have_text('核对所选关联')
        self.page.locator('#leader-review-unique').click()
        self.page.locator('#leader-review-save').click()
        self.page.locator('#leader-review-save').click()
        expect(self.page.locator('#utility')).not_to_be_visible()
        self.assertTrue(self.store.current(self.now)['departments'][child]['director'])
        self.assertEqual(self.store.current(self.now)['departments'][self.a]['director'],'')

    def test_person_editor_explicit_leader_checkbox_is_in_confirmation_batch(self):
        self.edit()
        self.page.locator('#set-department-leader').check()
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#edit-preview')).to_contain_text('外科 · 负责人')
        self.assertEqual(self.store.current(self.now)['departments'][self.b]['director'],'')
        self.page.locator('#edit-confirm-save').click()
        expect(self.page.locator('#editor')).not_to_be_visible()
        self.assertEqual(self.store.current(self.now)['departments'][self.b]['director'],self.person)

    def test_leader_candidate_confirmation_and_tree_directory(self):
        child=self.save('departments',dict(name='合成治疗组',parent=self.a,category='临床',status='启用'),self.old)
        leader=self.save('people',dict(employee_no='0301',name='合成组长',category='医生',department=child,position='组长',status='在职'),self.old)
        self.page.goto(self.url+'/#departments');self.page.reload()
        expect(self.page.locator('#department-directory')).to_contain_text('2 个一级')
        self.page.locator('#department-search').fill('合成治疗组')
        expect(self.page.locator('#department-directory-list')).to_contain_text('内科')
        self.page.locator(f'[data-workspace-department="{child}"]').click()
        expect(self.page.locator(f'[data-workspace-department="{child}"]')).to_be_focused()
        expect(self.page.locator('#workspace-department')).to_contain_text('待确认')
        expect(self.page.locator('#workspace-department')).to_contain_text('合成组长')
        self.assertEqual(self.store.current(self.now)['departments'][child]['director'],'')
        self.page.locator('[data-assign-leader]').click()
        expect(self.field('director')).to_have_value(leader)
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#edit-confirm')).to_be_visible()
        self.page.locator('#edit-confirm-save').click()
        expect(self.page.locator('#editor')).not_to_be_visible()
        expect(self.page.locator('#workspace-department')).to_contain_text('负责人：')
        self.assertEqual(self.store.current(self.now)['departments'][child]['director'],leader)
        self.assertEqual(self.store.current(self.now)['people'][leader]['position'],'组长')
        self.page.set_viewport_size(dict(width=390,height=844))
        expect(self.page.locator('#department-picker optgroup')).to_have_count(2)
        self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))

    def test_rollup_bed_maintenance_keeps_child_owner_and_returns_parent(self):
        child=self.save('departments',dict(name='床位二级组',parent=self.a,category='临床',status='启用'),self.old)
        self.save('buildings',dict(name='合成楼',floors=2,status='启用'),self.old)
        ward=self.save('wards',dict(name='合成病区',building='合成楼',floor='1层',count_mode='床位明细',status='启用'),self.old)
        for number,dep in [('001',self.a),('002',child)]:
            self.save('beds',dict(number=number,ward=ward,department=dep),self.old)
        self.page.goto(self.url+'/#departments');self.page.reload()
        expect(self.page.locator('#workspace-bed-total')).to_have_text('2 张')
        childgroup=self.page.locator('.workspace-ward').filter(has=self.page.locator(f'[data-bed-maintain][data-department="{child}"]'))
        expect(childgroup).to_contain_text('床位归属：内科 / 床位二级组')
        self.page.locator(f'[data-bed-maintain][data-department="{child}"]').click()
        expect(self.page.locator('#list-table tbody tr')).to_have_count(1)
        expect(self.page.locator('#list-table')).to_contain_text('002')
        self.page.locator('[data-new=beds]').first.click()
        expect(self.field('department')).to_have_value(child)
        self.page.keyboard.press('Escape')
        self.page.locator(f'[data-return-department="{self.a}"]').click()
        expect(self.page.locator('#workspace-bed-total')).to_have_text('2 张')

    def test_functional_hierarchy_excluded_from_business_counts_and_overview(self):
        parent=self.save('departments',dict(name='合成职能部门',category='职能',status='启用'),self.old)
        child=self.save('departments',dict(name='职能下级档案',parent=parent,category='临床',status='启用'),self.old)
        self.page.reload()
        expect(self.page.locator('button.stat[data-go="departments/active"] strong')).to_have_text('2 个')
        expect(self.page.locator(f'.overview-departments [data-overview-department="{child}"]')).to_have_count(0)
        self.page.evaluate("location.hash='data/departments'")
        expect(self.page.locator('#list-table')).to_contain_text('职能下级档案')

    def test_parent_department_rollup_overview_expansion_and_lists(self):
        child=self.save('departments',dict(name='合成二级组',parent=self.a,category='临床',status='启用'),self.old)
        for no,dep,grade in [('0100',self.a,'正高'),('0101',child,'中级')]:
            self.save('people',dict(employee_no=no,name='合成人员'+no,department=dep,category='医生',status='在职',grade=grade,completed_date=self.old),self.old)
        self.page.reload();self.overview_table()
        rootrow=self.page.locator('.overview-departments tr').filter(has=self.page.locator(f'[data-overview-department="{self.a}"]'))
        expect(rootrow.locator('[data-overview-people=all]')).to_have_text('2 人')
        expect(self.page.locator(f'.overview-departments [data-overview-department="{child}"]')).to_have_count(0)
        rootrow.locator('[data-overview-expand]').click()
        expect(self.page.locator(f'.overview-departments [data-overview-department="{child}"]')).to_be_visible()
        rootrow.locator('[data-overview-people=all]').click()
        expect(self.page.locator('#utility-content .activity')).to_have_count(2)
        self.page.keyboard.press('Escape')
        rootrow.locator('[data-overview-department]').click()
        self.page.locator('[data-workspace-tab=people]').click()
        expect(self.page.locator('#workspace-members .member-record')).to_have_count(2)
        expect(self.page.locator('#workspace-department')).to_contain_text('直属 1 人')
        self.page.evaluate("location.hash='data/people'")
        self.page.locator('#filter').select_option(self.a)
        expect(self.page.locator('#list-table tbody tr')).to_have_count(2)

    def test_medical_blue_theme_and_mobile_controls(self):
        self.overview_table()
        self.assertEqual(self.page.locator('body').evaluate('(e)=>getComputedStyle(e).backgroundColor'),'rgb(244, 247, 251)')
        self.assertEqual(self.page.locator('.app-header').evaluate('(e)=>getComputedStyle(e).backgroundColor'),'rgb(255, 255, 255)')
        active=self.page.locator('#nav a.active')
        self.assertEqual(active.evaluate('(e)=>getComputedStyle(e).backgroundColor'),'rgb(239, 246, 255)')
        active.focus()
        self.page.keyboard.press('ArrowRight')
        self.assertEqual(active.evaluate('(e)=>getComputedStyle(e).outlineStyle'),'solid')
        zero=self.page.locator('[data-overview-people="beds"]').first
        self.assertEqual(zero.evaluate('(e)=>getComputedStyle(e).color'),'rgb(29, 78, 216)')
        self.assertEqual(self.page.locator('button.stat strong').first.evaluate('(e)=>getComputedStyle(e).color'),'rgb(15, 23, 42)')
        self.quick_contacts()
        self.page.set_viewport_size(dict(width=390,height=844))
        for selector in ('#asof','#global-search','#quick-contact-search'):
            self.assertEqual(self.page.locator(selector).evaluate('(e)=>getComputedStyle(e).fontSize'),'16px')
        self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))

    def test_medical_blue_login_and_dialog_surfaces(self):
        self.edit()
        self.assertEqual(self.page.locator('#editor').evaluate('(e)=>getComputedStyle(e).backgroundColor'),'rgb(255, 255, 255)')
        self.assertEqual(self.field('name').evaluate('(e)=>getComputedStyle(e).color'),'rgb(15, 23, 42)')
        self.assertEqual(self.page.locator('#editor button[type=submit]').evaluate('(e)=>getComputedStyle(e).backgroundColor'),'rgb(29, 78, 216)')
        self.field('name').evaluate('(e)=>e.disabled=true')
        self.assertEqual(self.field('name').evaluate('(e)=>getComputedStyle(e).backgroundColor'),'rgb(241, 245, 249)')
        self.assertEqual(self.field('name').evaluate('(e)=>getComputedStyle(e).color'),'rgb(148, 163, 184)')
        self.field('name').evaluate('(e)=>e.disabled=false')
        context=self.browser.new_context(viewport=dict(width=390,height=844))
        self.addCleanup(context.close)
        page=context.new_page();page.goto(self.url)
        expect(page.locator('#login-title')).to_have_text('欢迎回来')
        self.assertEqual(page.locator('.login-card').evaluate('(e)=>getComputedStyle(e).backgroundColor'),'rgb(255, 255, 255)')
        self.assertEqual(page.locator('#password').evaluate('(e)=>getComputedStyle(e).fontSize'),'16px')
        self.assertGreaterEqual(page.locator('#login-submit').bounding_box()['height'],44)
        self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth'))

    def test_medical_blue_phone_display_preserves_text(self):
        self.save('contacts',dict(name='号码字号测试',kind='公用',phone='00123456789',short_phone='0012',status='启用'),self.old)
        self.page.goto(self.url+'/#contacts')
        self.page.reload()
        phone=self.page.locator('#list-table .phone').filter(has_text='00123456789')
        expect(phone).to_have_text('00123456789')
        self.assertEqual(phone.evaluate('(e)=>getComputedStyle(e).fontSize'),'18px')
        expect(self.page.locator('#list-table .phone').filter(has_text='0012').last).to_have_text('0012')

    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        executable = os.environ.get('CHROMIUM_PATH')
        if not executable and Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome').exists():
            executable = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
        cls.browser = cls.playwright.chromium.launch(executable_path=executable, headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name)/'medical.sqlite3')
        self.now = date.today().isoformat()
        self.old = (date.today()-timedelta(days=90)).isoformat()
        self.recent = (date.today()-timedelta(days=30)).isoformat()
        self.a = self.save('departments', dict(name='内科',category='临床',status='启用'), self.old)
        self.b = self.save('departments', dict(name='外科',category='临床',status='启用'), self.old)
        self.person = self.save('people', dict(employee_no='0001',name='测试医生',category='医生',department=self.a,
            position='无',status='在职',grade='中级',title='主治医师',phone='旧号码',completed_date=self.old), self.old)
        row = self.store.current(self.old)['people'][self.person]
        self.save('people', dict(row,department=self.b,grade='副高',title='副主任医师',phone='新号码'), self.recent,self.person)
        self.server = Server(('127.0.0.1',0),self.store)
        self.server.auth.setup('workflow-test-password')
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        def close_server():
            self.server.shutdown();self.server.server_close();self.thread.join()
        self.addCleanup(close_server)
        self.context = self.browser.new_context(viewport={'width':1440,'height':1050})
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()
        self.page.set_default_timeout(4000)
        self.errors = []
        self.page.on('pageerror',lambda error:self.errors.append(str(error)))
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.page.goto(self.url)
        self.page.locator('#password').fill('workflow-test-password')
        self.page.locator('#login-submit').click()
        self.page.wait_for_selector('#nav a')

    def tearDown(self):
        self.assertEqual(self.errors,[])

    def save(self,kind,data,at,id=None):
        return self.store.apply([dict(entity=kind,id=id,data=data,effective=at)])['ids'][0]

    def record(self,id=None,at=None):
        return self.store.current(at or self.now)['people'][id or self.person]

    def asof(self,at):
        self.page.locator('#asof').fill(at)
        self.page.locator('#asof').dispatch_event('change')
        expect(self.page.locator('#footer-date')).to_contain_text(at)

    def edit(self,id=None):
        self.page.evaluate("location.hash='data/people'")
        self.page.locator(f'#list-table [data-edit="people"][data-id="{id or self.person}"]').click()
        expect(self.page.locator('#editor')).to_be_visible()

    def field(self,key):
        field=self.page.locator(f'#editor [name="{key}"]')
        more=self.page.locator('#person-more')
        if more.count() and not field.is_visible():more.locator('summary').click()
        return field

    def effective(self,at,keep=True):
        handler=lambda dialog:dialog.accept() if keep else dialog.dismiss()
        self.page.on('dialog',handler)
        try:
            with self.page.expect_response(lambda r:'/api/state?date='+at in r.url):
                self.field('_effective').fill(at)
        finally:
            self.page.remove_listener('dialog',handler)
        expect(self.page.locator('#editor button[type=submit]')).to_be_enabled()

    def submit(self):
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#edit-preview')).to_be_visible()
        self.page.locator('#edit-confirm-save').click()
        expect(self.page.locator('#editor')).not_to_be_visible()

    def test_edit_confirmation_dialog_return_escape_and_save(self):
        self.edit();self.field('phone').fill('弹窗核对号码')
        before=len(self.store.history('people',self.person))
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.get_by_role('dialog',name='核对本次修改',exact=True)).to_be_visible()
        expect(self.page.locator('#edit-preview')).to_contain_text('弹窗核对号码')
        expect(self.page.locator('#edit-preview')).to_contain_text(self.now)
        expect(self.page.locator('#edit-confirm-back')).to_be_focused()
        self.assertEqual(len(self.store.history('people',self.person)),before)
        self.page.keyboard.press('Escape')
        expect(self.page.locator('#edit-confirm')).not_to_be_visible()
        expect(self.field('phone')).to_have_value('弹窗核对号码')
        expect(self.page.locator('#editor button[type=submit]')).to_be_focused()
        self.page.locator('#editor button[type=submit]').click()
        self.page.locator('#edit-confirm-back').click()
        self.field('phone').fill('再次核对号码')
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#edit-preview')).to_contain_text('再次核对号码')
        for width,height in ((1440,1050),(1366,768),(390,844)):
            self.page.set_viewport_size(dict(width=width,height=height))
            self.assertTrue(self.page.locator('#edit-confirm').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'))
            self.page.screenshot(path=str(Path(tempfile.gettempdir())/f'medical-edit-confirm-{width}.png'))
        self.page.locator('#edit-confirm-save').click()
        expect(self.page.locator('#edit-confirm')).not_to_be_visible()
        expect(self.page.locator('#editor')).not_to_be_visible()
        self.assertEqual(self.record()['phone'],'再次核对号码')
        self.assertEqual(len(self.store.history('people',self.person)),before+1)

    def test_edit_confirmation_conflict_returns_to_form(self):
        self.edit();self.field('phone').fill('待保存号码')
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#edit-confirm')).to_be_visible()
        self.save('people',dict(self.record(),phone='其他窗口号码'),self.now,self.person)
        self.page.locator('#edit-confirm-save').click()
        expect(self.page.locator('#edit-confirm')).not_to_be_visible()
        expect(self.page.locator('#editor')).to_be_visible()
        expect(self.page.locator('#form-error')).to_contain_text('数据已变化')
        expect(self.field('phone')).to_have_value('待保存号码')
        self.assertEqual(self.record()['phone'],'其他窗口号码')

    def test_edit_confirmation_saving_blocks_duplicate_and_escape(self):
        self.edit();self.field('phone').fill('仅保存一次')
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#edit-confirm')).to_be_visible()
        before=len(self.store.history('people',self.person))
        requests=[]
        def delay(route):
            requests.append(route)
        self.page.route('**/api/save',delay)
        self.page.locator('#edit-confirm-save').click()
        expect(self.page.locator('#edit-confirm-save')).to_be_disabled()
        self.page.keyboard.press('Escape')
        expect(self.page.locator('#edit-confirm')).to_be_visible()
        self.page.evaluate("document.querySelector('#edit-form').requestSubmit(document.querySelector('#edit-confirm-save'))")
        self.assertEqual(len(requests),1)
        requests[0].continue_()
        expect(self.page.locator('#editor')).not_to_be_visible()
        self.assertEqual(len(self.store.history('people',self.person)),before+1)

    def test_edit_confirmation_discards_late_preflight_after_typing(self):
        self.edit();self.field('phone').fill('旧预检号码')
        pending=[]
        self.page.route('**/api/save',lambda route:pending.append(route))
        self.page.locator('#editor button[type=submit]').click()
        self.field('phone').fill('后续输入号码')
        pending[0].continue_()
        expect(self.page.locator('#editor button[type=submit]')).to_be_enabled()
        self.page.unroute('**/api/save')
        expect(self.page.locator('#edit-confirm')).not_to_be_visible()
        self.submit()
        self.assertEqual(self.record()['phone'],'后续输入号码')

    def test_edit_confirmation_long_public_contact_keeps_actions_visible(self):
        self.page.evaluate("location.hash='contacts'")
        self.page.locator('[data-new="contacts"]').click()
        self.field('kind').select_option('公用')
        self.field('name').fill('测试部门办公室电话')
        self.field('contact_name').fill('测试联系人')
        self.field('department').select_option(self.a)
        self.field('short_phone').fill('1234')
        self.field('notes').fill('用于核对较长备注与换行。\n'*40)
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#edit-confirm')).to_be_visible()
        self.page.set_viewport_size(dict(width=390,height=844))
        self.assertTrue(self.page.locator('#edit-confirm').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'))
        self.assertTrue(self.page.locator('#edit-preview').evaluate('(e)=>e.scrollHeight>e.clientHeight'))
        self.assertTrue(self.page.locator('#edit-confirm-save').evaluate('(e)=>e.getBoundingClientRect().bottom<=innerHeight'))
        self.page.screenshot(path=str(Path(tempfile.gettempdir())/'medical-edit-confirm-contact-390.png'))
        self.page.locator('#edit-confirm-back').click()
        expect(self.field('name')).to_have_value('测试部门办公室电话')

    def overview_table(self):
        self.page.locator('[data-cockpit-mode=table]').click()

    def quick_contacts(self):
        self.page.locator('[data-cockpit-contacts]').click()

    def click_backdrop(self):
        self.page.mouse.click(3,3)

    def test_backdrop_closes_only_top_dialog_and_clean_editor(self):
        self.page.evaluate("location.hash='data/people'")
        self.page.locator(f'[data-detail="people"][data-id="{self.person}"]').first.click()
        self.page.locator(f'#detail [data-edit="people"][data-id="{self.person}"]').click()
        expect(self.page.locator('#editor')).to_be_visible()
        self.click_backdrop()
        expect(self.page.locator('#editor')).not_to_be_visible()
        expect(self.page.locator('#detail')).to_be_visible()
        self.click_backdrop()
        expect(self.page.locator('#detail')).not_to_be_visible()
        self.page.evaluate("location.hash='dashboard'")
        self.overview_table()
        self.page.locator('[data-overview-people=on_duty]').first.click()
        expect(self.page.locator('#utility')).to_be_visible()
        self.click_backdrop()
        expect(self.page.locator('#utility')).not_to_be_visible()

    def test_backdrop_dirty_editor_cancel_then_discard(self):
        self.edit();self.field('phone').fill('未保存输入')
        before=len(self.store.history())
        self.page.once('dialog',lambda d:d.dismiss());self.click_backdrop()
        expect(self.page.locator('#editor')).to_be_visible()
        expect(self.field('phone')).to_have_value('未保存输入')
        self.page.once('dialog',lambda d:d.accept());self.click_backdrop()
        expect(self.page.locator('#editor')).not_to_be_visible()
        self.assertEqual(len(self.store.history()),before)
        self.assertEqual(self.record()['phone'],'新号码')

    def test_backdrop_confirm_returns_to_editor_and_drag_does_not_close(self):
        self.edit();self.field('phone').fill('核对后返回')
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#edit-confirm')).to_be_visible()
        self.click_backdrop()
        expect(self.page.locator('#edit-confirm')).not_to_be_visible()
        expect(self.page.locator('#editor')).to_be_visible()
        expect(self.field('phone')).to_have_value('核对后返回')
        box=self.page.locator('#editor .dialog-head h2').bounding_box()
        self.page.mouse.move(box['x']+10,box['y']+10);self.page.mouse.down()
        self.page.mouse.move(3,3);self.page.mouse.up()
        expect(self.page.locator('#editor')).to_be_visible()
        self.page.locator('#form-fields').click(position={'x':5,'y':5})
        expect(self.page.locator('#editor')).to_be_visible()

    def test_backdrop_saving_keeps_confirmation_open(self):
        self.edit();self.field('phone').fill('保存中不可退出')
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#edit-confirm')).to_be_visible()
        pending=[];self.page.route('**/api/save',lambda route:pending.append(route))
        self.page.locator('#edit-confirm-save').click()
        self.click_backdrop()
        expect(self.page.locator('#edit-confirm')).to_be_visible()
        pending[0].continue_()
        expect(self.page.locator('#editor')).not_to_be_visible()
        self.assertEqual(self.record()['phone'],'保存中不可退出')

    def test_editor_header_stays_visible_when_scrolled(self):
        self.edit();self.field('phone').fill('滚动检查')
        for width,height in ((1440,1050),(1366,768),(390,844)):
            self.page.set_viewport_size(dict(width=width,height=height))
            self.page.locator('#editor').evaluate('(e)=>e.scrollTop=e.scrollHeight')
            self.assertTrue(self.page.locator('#editor').evaluate('(e)=>e.querySelector(".dialog-head").getBoundingClientRect().top>=e.getBoundingClientRect().top-1'))
            self.page.screenshot(path=str(Path(tempfile.gettempdir())/f'medical-dialog-header-{width}.png'))

    def test_import_backdrop_preserves_selection_and_blocks_during_request(self):
        from openpyxl import Workbook
        book=Workbook();book.active.append(['电话名称／个人姓名','类型','短号','状态']);book.active.append(['测试公用电话','公用','1234','启用'])
        stream=io.BytesIO();book.save(stream);book.close()
        self.page.evaluate("location.hash='data/exchange'")
        self.page.locator('[data-import="contacts"]').click()
        self.page.locator('#import-file').set_input_files(dict(name='contacts.xlsx',mimeType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',buffer=stream.getvalue()))
        self.page.once('dialog',lambda d:d.dismiss());self.click_backdrop()
        expect(self.page.locator('#utility')).to_be_visible()
        pending=[];self.page.route('**/api/import/preview',lambda route:pending.append(route))
        self.page.locator('#import-preview').click()
        expect(self.page.locator('#utility')).to_have_attribute('aria-busy','true')
        self.click_backdrop()
        self.page.locator('#utility [data-close="utility"]').click()
        self.page.keyboard.press('Escape')
        expect(self.page.locator('#utility')).to_be_visible()
        self.assertEqual(len(pending),1)
        pending[0].continue_()
        expect(self.page.locator('#import-result')).to_contain_text('待保存 1 条')
        self.page.once('dialog',lambda d:d.accept());self.click_backdrop()
        expect(self.page.locator('#utility')).not_to_be_visible()
        self.assertFalse(self.store.current(self.now)['contacts'])

    def test_overview_all_statistics_open_details(self):
        self.seed_beds();self.page.reload();self.overview_table()
        for mode,label in [('all','当前科室人数'),('on_duty','目前在岗'),('off_duty','当前脱岗人员'),('rotation','当前轮转'),('beds','开放床位')]:
            button=self.page.locator(f'.overview-departments [data-overview-people="{mode}"][data-department="{self.b}"]')
            expect(button).to_be_visible();button.click()
            expect(self.page.locator('#utility-title')).to_contain_text(label)
            expect(self.page.locator('#utility-content')).to_contain_text(self.now)
            if mode in ('all','on_duty'):expect(self.page.locator('#utility-content')).to_contain_text('测试医生')
            if mode=='beds':expect(self.page.locator('#utility-content')).to_contain_text('张')
            self.page.locator('#utility [data-close]').click()

    def test_overview_study_rotation_counts_open_matching_people(self):
        self.save('activities',dict(person=self.person,kind='进修',start=self.now,end=self.now,destination='外院进修',off_duty='脱岗',status='有效'),self.now)
        p=self.save('people',dict(employee_no='0099',name='轮转测试',category='医生',department='__unassigned__',status='在职'),self.now)
        self.save('rotations',dict(person=p,department=self.a,start=self.now,end=self.now,status='有效'),self.now)
        self.page.reload();self.overview_table()
        study=self.page.locator(f'[data-overview-people=off_duty][data-department="{self.b}"]')
        expect(study).to_have_text('1 人');study.click()
        expect(self.page.locator('#utility-content')).to_contain_text('测试医生')
        self.page.locator('#utility [data-close]').click()
        rotation=self.page.locator(f'[data-overview-people=rotation][data-department="{self.a}"]')
        expect(rotation).to_have_text('1 人');rotation.click()
        expect(self.page.locator('#utility-content')).to_contain_text('轮转测试')
        self.page.locator('#utility [data-close]').click()
        self.page.set_viewport_size(dict(width=390,height=844))
        self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))

    def test_overview_uses_card_scroll_for_all_departments(self):
        # Leave enough document scroll range for the header to reach the top,
        # independently of the theme's row and heading metrics.
        for i in range(29):self.save('departments',dict(name=f'测试科室{i:02d}',category='临床',status='启用'),self.old)
        self.page.reload();self.overview_table()
        table=self.page.locator('.overview-columns .table-wrap')
        expect(table.locator('tbody tr')).to_have_count(31)
        self.assertTrue(table.evaluate('(e)=>e.scrollHeight>e.clientHeight'))
        row=table.locator('tbody tr').first.bounding_box()
        self.assertLessEqual(row['height'],44)
        output=Path(tempfile.gettempdir())/'medical-overview-scroll.png'
        self.page.screenshot(path=str(output),full_page=True)
        header=table.locator('th').first
        table.evaluate('(e)=>e.scrollTop=100')
        self.assertAlmostEqual(header.bounding_box()['y'],table.bounding_box()['y'],delta=2)
        self.page.set_viewport_size(dict(width=390,height=844))
        self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))

    def test_building_floor_select_and_mobile_allocation(self):
        self.save('buildings',dict(name='1号楼',aliases='一期',floors=10,status='启用'),self.old)
        self.save('buildings',dict(name='6号楼',aliases='二期',floors=12,status='启用'),self.old)
        self.page.goto(self.url+'/#beds/wards')
        self.page.locator('[data-new="wards"]').first.click()
        self.page.locator('#editor [name=building]').select_option('6号楼')
        self.page.locator('#editor [name=floor]').select_option('12层')
        self.page.set_viewport_size(dict(width=390,height=844))
        self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
        self.assertTrue(self.page.locator('#editor').evaluate('(d)=>d.scrollWidth<=d.clientWidth'))
        self.page.set_viewport_size(dict(width=1440,height=1050))
        output=Path(os.environ.get('WORKFLOW_SCREENSHOTS',str(Path(tempfile.gettempdir())/'medical-workflow-screenshots')))
        output.mkdir(parents=True,exist_ok=True)
        self.page.screenshot(path=str(output/'building-floor-editor.png'))
        self.page.locator('#editor [name=building]').select_option('1号楼')
        expect(self.page.locator('#editor [name=floor]')).to_have_value('')
        self.assertEqual(self.page.locator('#editor [name=floor] option').count(),11)
        self.page.locator('#editor [name=name]').fill('新病区')
        self.page.locator('#editor [name=aliases]').fill('病区别称')
        self.page.locator('#editor [name=floor]').select_option('10层')
        self.page.locator('#editor [name=count_mode]').select_option('数量台账')
        self.page.locator('#editor button[type=submit]').click()
        self.page.locator('#edit-confirm-save').click()
        expect(self.page.locator('#editor')).not_to_be_visible()
        self.page.goto(self.url+'/#beds/allocations')
        self.page.locator('[data-new="allocations"]').first.click()
        ward=self.store.view(self.now)['data']['wards'][0]['id']
        self.page.locator('#editor [name=ward]').select_option(ward)
        self.page.locator('#editor [name=department]').select_option('__mobile__')
        self.page.locator('#editor [name=count]').fill('5')
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#edit-preview')).to_contain_text('机动床位')
        self.page.locator('#edit-confirm-save').click()
        expect(self.page.locator('#editor')).not_to_be_visible()
        self.page.goto(self.url+'/#beds/summary')
        expect(self.page.locator('#bed-summary')).to_contain_text('机动床位')
        self.page.goto(self.url+'/#data/buildings')
        expect(self.page.locator('#list-table')).to_contain_text('6号楼')

    def test_dashboard_people_and_departments_open_matching_status(self):
        self.save('departments',dict(name='停用科室',category='医技',status='停用'),self.recent)
        self.save('people',dict(employee_no='0099',name='离职人员',category='医生',department=self.a,
            position='无',status='离职'),self.recent)
        self.page.reload()
        self.page.locator('.stat').nth(0).click()
        expect(self.page.locator('#status-filter')).to_have_value('在职')
        expect(self.page.locator('#list-table tbody tr')).to_have_count(1)
        expect(self.page.locator('#list-table')).not_to_contain_text('离职人员')
        self.page.locator('#status-filter').select_option('')
        expect(self.page.locator('#list-table tbody tr')).to_have_count(2)
        self.page.evaluate("location.hash='dashboard'")
        self.page.locator('.stat[data-go="departments/active"]').click()
        expect(self.page.locator('#status-filter')).to_have_value('启用')
        expect(self.page.locator('#list-table tbody tr')).to_have_count(2)
        self.page.reload()
        expect(self.page.locator('#status-filter')).to_have_value('启用')
        self.page.locator('#status-filter').select_option('')
        expect(self.page.locator('#list-table tbody tr')).to_have_count(3)

    def test_dashboard_beds_open_count_basis_before_number_details(self):
        self.seed_beds();self.page.reload()
        self.page.locator('.stat[data-go="beds/summary"]').click()
        expect(self.page.locator('#bed-summary')).to_be_visible()
        expect(self.page.locator('#bed-summary')).to_contain_text('共 7 张')
        expect(self.page.locator('#bed-summary')).to_contain_text('数量台账')
        expect(self.page.locator('#bed-summary')).to_contain_text('床号待补齐 3 张')
        expect(self.page.locator('#bed-summary tbody tr')).to_have_count(2)
        self.page.reload()
        expect(self.page.locator('#bed-summary')).to_contain_text('共 7 张')
        self.page.locator('[data-tab=beds]').click()
        expect(self.page.locator('#list-table tbody tr')).to_have_count(4)

    def test_dashboard_current_rotations_list_people_and_export_at_view_date(self):
        from openpyxl import load_workbook
        trainee=self.save('people',dict(employee_no='0088',name='轮转医生',category='医生',department='__unassigned__',
            position='无',status='在职'),self.old)
        for start,end in [(self.old,(date.today()-timedelta(days=1)).isoformat()),
                          (self.now,(date.today()+timedelta(days=30)).isoformat())]:
            self.save('rotations',dict(person=trainee,department=self.b,start=start,end=end,status='有效'),self.old)
        self.page.reload()
        self.page.evaluate("location.hash='rotations/current'")
        expect(self.page.locator('#row-count')).to_have_text('1 人')
        expect(self.page.locator('#list-table tbody tr')).to_have_count(1)
        expect(self.page.locator('#list-table')).to_contain_text('轮转医生')
        with self.page.expect_download() as dl:self.page.locator('[data-action=export]').click()
        file=Path(self.temp.name)/'rotating.xlsx';dl.value.save_as(file)
        wb=load_workbook(file);self.assertEqual(wb.active.max_row,3)
        headers=[c.value for c in wb.active[2]]
        row=dict(zip(headers,next(wb.active.iter_rows(min_row=3,values_only=True))))
        self.assertEqual((row['当前轮转科室'],row['当前阶段开始']),('外科',self.now));wb.close()
        self.asof((date.today()+timedelta(days=31)).isoformat())
        expect(self.page.locator('#row-count')).to_have_text('0 人')
        expect(self.page.locator('[data-action=export]')).to_be_disabled()
        self.page.locator('[data-go=rotations]').click()
        expect(self.page.locator('#list-table tbody tr')).to_have_count(2)

    def test_bed_tab_reclick_clears_department_scope(self):
        self.seed_beds();self.page.reload()
        self.page.locator('.stat[data-go="beds/summary"]').click()
        self.page.locator(f'#bed-summary [data-bed-maintain=beds][data-ward="{self.w1}"]').click()
        expect(self.page.locator('#list-table tbody tr')).to_have_count(2)
        self.page.locator('[data-tab=beds]').click()
        expect(self.page.locator('#list-table tbody tr')).to_have_count(4)

    def test_home_workspace_selects_department_without_modal_and_keeps_scope_separate(self):
        self.seed_members();self.seed_beds();self.page.reload();self.page.evaluate("location.hash='departments'")
        self.page.locator(f'[data-workspace-department="{self.b}"]').click()
        expect(self.page.locator('#workspace-department')).to_contain_text('外科')
        expect(self.page.locator('#detail')).not_to_be_visible()
        self.page.locator('[data-workspace-tab=people]').click()
        expect(self.page.locator('#workspace-members .member-record')).to_have_count(3)
        self.page.locator('[data-workspace-scope=on_duty]').click()
        expect(self.page.locator('#workspace-members .member-record')).to_have_count(2)
        self.page.locator('.workspace-tabs [data-workspace-tab=beds]').click()
        expect(self.page.locator('#workspace-pane')).to_contain_text('待补齐 3 张')
        self.page.locator(f'#workspace-pane [data-detail=beds][data-id="{self.beds[0]}"]').click()
        expect(self.page.locator('#detail')).to_be_visible()
        self.page.locator('#detail [data-close]').click()
        expect(self.page.locator('.workspace-tabs [data-workspace-tab=beds]')).to_have_attribute('aria-pressed','true')
        self.page.locator('[data-workspace-tab=people]').click()
        expect(self.page.locator('#workspace-members .member-record')).to_have_count(2)
        self.page.locator('[data-workspace-tab=archive]').click()
        self.page.locator('[data-workspace-history]').click()
        expect(self.page.locator('[data-department-tab=archive]')).to_have_attribute('aria-pressed','true')

    def test_quick_contact_compact_three_fields_and_copy(self):
        self.save('contacts',dict(name='测试部门电话',kind='公用',department=self.a,contact_name='测试联系人',short_phone='6305',extra='6317',status='启用'),self.old)
        self.page.reload();self.quick_contacts()
        self.page.locator('#quick-contact-search').fill('测试联系人')
        row=self.page.locator('#quick-contact-list .quick-contact-row')
        expect(row).to_contain_text('测试部门电话')
        expect(row.locator('.quick-contact-person')).to_have_text('测试联系人')
        expect(row.locator('[data-quick-copy="6305"]')).to_be_visible()
        expect(row.locator('[data-quick-copy="6317"]')).to_be_visible()
        expect(row).not_to_contain_text('联系人：')
        expect(row).not_to_contain_text('短号')
        expect(row.locator('.quick-contact-name')).to_have_attribute('title','内科')
        self.page.evaluate("Object.defineProperty(navigator,'clipboard',{value:{writeText:async(v)=>{window.copiedQuickNumber=v}}})")
        row.locator('[data-quick-copy="6305"]').focus();self.page.keyboard.press('Enter')
        expect(self.page.locator('#toast')).to_contain_text('已复制 6305')
        self.assertEqual(self.page.evaluate('window.copiedQuickNumber'),'6305')
        for width,height in ((1440,1050),(1366,768),(1000,900),(390,844)):
            self.page.set_viewport_size(dict(width=width,height=height))
            self.assertTrue(row.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'))
            self.assertTrue(self.page.locator('#quick-contacts').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'))
            self.page.screenshot(path=str(Path(tempfile.gettempdir())/f'medical-quick-contact-compact-{width}.png'))
        row.locator('.quick-contact-name').click()
        expect(self.page.locator('#detail')).to_be_visible()
        expect(self.page.locator('#detail-content')).to_contain_text('测试联系人')
        self.page.keyboard.press('Escape')
        self.page.evaluate("location.hash='contacts'")
        expect(self.page.locator('#list-table')).to_contain_text('联系人')
        expect(self.page.locator('#list-table')).to_contain_text('类型')
        expect(self.page.locator('#list-table')).to_contain_text('状态')

    def test_quick_contact_long_number_preserves_purpose_and_copy_failure(self):
        self.save('contacts',dict(name='测试办公室固定电话',kind='公用',department=self.a,contact_name='测试联系人',phone='021-12345678',extra='夜间应急：8000',status='启用'),self.old)
        self.page.reload();self.quick_contacts();self.page.locator('#quick-contact-search').fill('021-12345678')
        row=self.page.locator('#quick-contact-list .quick-contact-row')
        expect(row).to_have_class('quick-contact-row has-long-number')
        expect(row.locator('.quick-contact-extra')).to_have_text('夜间应急：8000')
        self.page.evaluate("Object.defineProperty(navigator,'clipboard',{value:{writeText:async()=>{throw Error('unavailable')}}})")
        row.locator('[data-quick-copy="021-12345678"]').click()
        expect(self.page.locator('#toast')).to_contain_text('无法复制')
        for width,height in ((1000,900),(390,844)):
            self.page.set_viewport_size(dict(width=width,height=height))
            self.assertTrue(row.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'))

    def test_quick_contacts_use_real_enabled_records_and_follow_manual_phone_changes(self):
        self.seed_contacts()
        self.save('contacts',dict(name='停用公用号码',kind='公用',group='医务科',phone='停用100',status='停用'),self.old)
        self.page.reload();self.quick_contacts()
        expect(self.page.locator('#quick-contact-list')).to_contain_text('固定电话-100')
        expect(self.page.locator('#quick-contact-list')).to_contain_text('夜间应急')
        expect(self.page.locator('#quick-contact-list')).not_to_contain_text('停用100')
        self.page.locator('#quick-contact-search').fill('测试医生')
        expect(self.page.locator('#quick-contact-list')).to_contain_text('新号码')
        self.page.locator(f'#quick-contact-list [data-detail=people][data-id="{self.person}"]').click()
        self.page.locator('#detail [data-edit=people]').click()
        self.field('phone').fill('快速联系新号码');self.submit()
        self.page.locator('#detail [data-close]').click()
        expect(self.page.locator('#quick-contact-list')).to_contain_text('快速联系新号码')
        self.asof(self.old)
        expect(self.page.locator('#quick-contact-list')).to_contain_text('旧号码')
        expect(self.page.locator('#quick-contact-list')).not_to_contain_text('快速联系新号码')
        self.save('people',dict(self.record(),status='离职'),self.now,self.person)
        self.asof(self.now)
        expect(self.page.locator('#quick-contact-list')).to_contain_text('没有匹配')

    def test_home_workspace_history_beds_and_mobile_picker(self):
        self.seed_beds()
        row=self.store.current(self.now)['beds'][self.beds[0]]
        self.save('beds',dict(row,department=self.a),self.now,self.beds[0])
        self.page.reload();self.page.evaluate("location.hash='departments'")
        self.page.locator(f'[data-workspace-department="{self.b}"]').click()
        expect(self.page.locator('.workspace-tabs [data-workspace-tab=beds]')).to_have_attribute('aria-pressed','true')
        expect(self.page.locator('#workspace-bed-total')).to_have_text('6 张')
        self.asof(self.old)
        expect(self.page.locator('#workspace-bed-total')).to_have_text('7 张')
        self.page.set_viewport_size(dict(width=390,height=844))
        self.page.locator('#department-picker').select_option(self.a)
        expect(self.page.locator('#workspace-title')).to_have_text('内科')
        self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))

    def test_home_workspace_empty_history_and_directory_no_match(self):
        self.page.evaluate("location.hash='departments'")
        self.page.locator('#department-search').fill('不存在科室')
        expect(self.page.locator('#department-directory-list')).to_contain_text('没有匹配科室')
        self.page.locator('#department-search').fill('')
        self.page.evaluate("location.hash='dashboard'")
        self.quick_contacts()
        self.page.locator('#quick-contact-search').fill('没有此号码')
        expect(self.page.locator('#quick-contact-list')).to_contain_text('没有匹配')
        self.page.evaluate("location.hash='departments'")
        self.asof((date.today()-timedelta(days=100)).isoformat())
        expect(self.page.locator('#workspace-department')).to_contain_text('暂无启用科室')
        expect(self.page.locator('#department-picker option')).to_have_count(0)

    def test_home_workspace_keyboard_keeps_focus_after_switching_section(self):
        self.page.evaluate("location.hash='departments'")
        button=self.page.locator('.workspace-tabs [data-workspace-tab=people]')
        button.focus();self.page.keyboard.press('Enter')
        expect(button).to_have_attribute('aria-pressed','true')
        expect(button).to_be_focused()
        self.page.keyboard.press('Tab')
        expect(self.page.locator('.workspace-tabs [data-workspace-tab=beds]')).to_be_focused()

    def test_department_workspace_switches_sections_and_restores_bed_tab(self):
        self.seed_members();self.seed_beds();self.seed_contacts();self.page.reload();self.department()
        self.assertGreater(self.page.locator('#detail').bounding_box()['width'],1000)
        expect(self.page.locator('#department-members')).to_be_visible()
        expect(self.page.locator('#department-beds')).not_to_be_visible()
        self.page.locator('[data-department-tab=beds]').click()
        expect(self.page.locator('#department-beds')).to_be_visible()
        expect(self.page.locator('#department-members')).not_to_be_visible()
        self.page.locator(f'#department-beds [data-detail=beds][data-id="{self.beds[0]}"]').click()
        self.page.locator('#detail-back').click()
        expect(self.page.locator('[data-department-tab=beds]')).to_have_attribute('aria-pressed','true')
        expect(self.page.locator('#department-beds')).to_be_visible()
        self.page.locator('[data-department-tab=contacts]').click()
        expect(self.page.locator('#department-contacts')).to_contain_text('新号码')
        self.page.locator('[data-department-tab=contacts]').focus()
        self.page.keyboard.press('Enter')
        expect(self.page.locator('#department-contacts')).to_be_visible()
        self.page.locator('[data-department-tab=archive]').click()
        self.page.locator('#detail summary').filter(has_text='科室基本资料').click()
        expect(self.page.locator('#department-archive')).to_contain_text('外科')
        self.page.locator('#detail [data-close]').click()
        self.asof(self.old);self.department()
        self.page.locator('[data-department-tab=people]').click()
        expect(self.page.locator('#department-members')).not_to_contain_text('测试医生')

    def test_confirmed_pages_separate_overview_and_department_directory(self):
        self.overview_table()
        expect(self.page.locator('#department-directory')).to_have_count(0)
        expect(self.page.locator('.overview-columns')).to_be_visible()
        self.quick_contacts()
        expect(self.page.locator('#quick-contacts')).to_be_visible()
        self.page.locator('#quick-contacts-dialog [data-close]').click()
        expect(self.page.locator('.stat-label')).to_have_text(['在职人员','目前在岗','当前脱岗','开放床位','启用科室'])
        self.page.locator('[data-overview-department]').first.click()
        expect(self.page.locator('#department-directory')).to_be_visible()
        expect(self.page.locator('#workspace-department')).to_be_visible()
        expect(self.page.locator('.stat')).to_have_count(0)
        self.page.locator('#nav a[href="#dashboard"]').click()
        expect(self.page.locator('#department-directory')).to_have_count(0)

    def test_overview_on_duty_card_excludes_detached_people(self):
        self.seed_members();self.page.reload()
        self.page.locator('.duty-stat .stat-main').click()
        expect(self.page.locator('#list-table tbody tr')).to_have_count(2)
        expect(self.page.locator('#list-table')).not_to_contain_text('测试医生')

    def test_settled_person_edit(self):
        self.edit();self.field('phone').fill('今天电话');self.submit()
        self.assertEqual(self.record()['phone'],'今天电话')
        self.assertEqual(self.record()['completed_date'],self.old)
        self.assertEqual(self.record(at=self.old)['phone'],'旧号码')
        self.edit();self.field('completed_date').fill(self.recent)
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#edit-confirm')).to_be_visible()
        expect(self.field('_effective')).to_have_value(self.now)

    def test_top_navigation_and_account_menu_work_on_desktop_and_mobile(self):
        for width,height in [(1366,768),(390,844)]:
            self.page.set_viewport_size(dict(width=width,height=height))
            self.assert_primary_navigation()
            self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            for _,route in self.A3_LINKS[1:]+self.A3_LINKS[:1]:
                if not self.page.locator(f'#nav a[href="#{route}"]').is_visible():
                    self.page.locator('[data-cockpit-menu]').click()
                self.page.locator(f'#nav a[href="#{route}"]').click()
                expect(self.page.locator(f'#nav a[href="#{route}"]')).to_have_class('active')
                expect(self.page.locator('#nav [aria-current="page"]')).to_have_attribute('href','#'+route)
                if route=='data/people':
                    self.page.locator('[data-personnel-tab="rotations"]').click()
                    expect(self.page.locator('[data-personnel-tab="rotations"]')).to_have_attribute('aria-pressed','true')
                    expect(self.page.locator('#nav [aria-current="page"]')).to_have_text('人员管理')
                elif route=='beds/workspace':
                    self.page.locator('.bed-view-switch [data-go="beds/beds"]').click()
                    expect(self.page.locator('[data-tab="beds"]')).to_have_attribute('aria-pressed','true')
                    expect(self.page.locator('#nav [aria-current="page"]')).to_have_text('病区与床位')
            if not self.page.locator('.account-menu summary').is_visible():
                self.page.locator('[data-cockpit-menu]').click()
            self.page.locator('.account-menu summary').click()
            expect(self.page.locator('#change-password')).to_be_visible()
            expect(self.page.locator('#logout')).to_be_visible()
            expect(self.page.locator('#shutdown')).to_be_visible()
            self.page.locator('#change-password').click()
            expect(self.page.locator('#password-form')).to_be_visible()
            self.page.locator('#utility [data-close]').click()
            if self.page.locator('.account-menu').evaluate('(d)=>d.open'):
                self.page.locator('.account-menu summary').click()
        self.page.locator('.account-menu summary').focus()
        self.page.keyboard.press('Enter')
        self.page.locator('#logout').click()
        expect(self.page.locator('#password')).to_be_visible()
        self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
        self.page.locator('#password').fill('workflow-test-password')
        self.page.locator('#login-submit').click()
        self.assert_primary_navigation()

    def test_historical_edit_baseline(self):
        self.asof(self.old);self.edit()
        expect(self.field('_effective')).to_have_value(self.now)
        expect(self.field('department')).to_have_value(self.b)
        expect(self.field('grade')).to_have_value('副高')
        self.field('phone').fill('今天电话');self.submit()
        self.assertEqual((self.record()['department'],self.record()['grade']),(self.b,'副高'))
        self.assertEqual(self.record(at=self.old)['phone'],'旧号码')

    def test_history_query_keeps_last_selected_date_when_responses_reverse(self):
        self.page.evaluate("location.hash='contacts'")
        expect(self.page.locator('#list-table')).to_contain_text('新号码')
        pending=[]
        self.page.route('**/api/state?date='+self.old,lambda route:pending.append(route),times=1)
        self.page.locator('#asof').fill(self.old)
        for _ in range(40):
            if pending:break
            self.page.wait_for_timeout(25)
        self.assertEqual(len(pending),1)
        with self.page.expect_response(lambda response:'/api/state?date='+self.now in response.url):
            self.page.locator('#asof').fill(self.now)
        expect(self.page.locator('#footer-date')).to_contain_text(self.now)
        with self.page.expect_response(lambda response:'/api/state?date='+self.old in response.url):
            pending[0].continue_()
        self.page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
        expect(self.page.locator('#asof')).to_have_value(self.now)
        expect(self.page.locator('#footer-date')).to_contain_text(self.now)
        expect(self.page.locator('#list-table')).to_contain_text('新号码')
        expect(self.page.locator('#list-table')).not_to_contain_text('旧号码')

    def test_effective_date_change_keeps_only_intended_edits(self):
        self.edit();self.field('phone').fill('有意修改')
        self.effective(self.old)
        expect(self.field('department')).to_have_value(self.a)
        expect(self.field('grade')).to_have_value('中级')
        expect(self.field('phone')).to_have_value('有意修改')
        self.effective(self.now,keep=False)
        expect(self.field('phone')).to_have_value('新号码')
        expect(self.field('department')).to_have_value(self.b)
        self.page.route('**/api/state?date='+self.old,lambda route:route.fulfill(status=500,json={'error':'测试读取失败'}))
        self.field('_effective').fill(self.old)
        expect(self.page.locator('#form-error')).to_contain_text('读取失败')
        expect(self.page.locator('#editor button[type=submit]')).to_be_disabled()

    def test_editor_ignores_out_of_order_baselines(self):
        self.edit();pending=[]
        self.page.route('**/api/state?date='+self.old,lambda route:pending.append(route),times=1)
        self.field('_effective').fill(self.old)
        self.page.wait_for_timeout(100)
        self.effective(self.recent)
        self.assertTrue(pending)
        pending[0].continue_()
        self.page.wait_for_timeout(150)
        expect(self.field('_effective')).to_have_value(self.recent)
        expect(self.field('department')).to_have_value(self.b)
        self.field('phone').fill('正确日期');self.submit()
        self.assertEqual(self.record(at=self.recent)['phone'],'正确日期')
        self.assertEqual(self.record(at=self.old)['phone'],'旧号码')

    def test_editor_concurrent_update_is_not_overwritten(self):
        self.edit();self.field('phone').fill('窗口旧编辑')
        self.save('people',dict(self.record(),phone='其他窗口更新'),self.now,self.person)
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#form-error')).to_contain_text('数据已变化')
        self.assertEqual(self.record()['phone'],'其他窗口更新')

    def test_historical_settlement_date_keeps_current_effective_and_saves(self):
        self.edit()
        self.field('completed_date').fill(self.recent)
        expect(self.field('_effective')).to_have_value(self.now)
        expect(self.page.locator('#editor button[type=submit]')).to_be_enabled()
        self.submit()
        self.assertEqual(self.record(at=self.now)['completed_date'],self.recent)

    def test_settlement_before_creation_has_explicit_backfill(self):
        person=self.save('people',dict(employee_no='EARLY01',name='合成补录人员',category='医生',department=self.a,status='在职'),self.recent)
        self.page.reload();self.edit(person)
        self.field('completed_date').fill(self.old)
        self.page.locator('#editor [name=_effective]').fill(self.old)
        expect(self.page.locator('#editor-backfill')).to_be_visible()
        self.page.locator('#editor-backfill').click()
        expect(self.page.locator('#editor button[type=submit]')).to_be_enabled()
        expect(self.field('department')).to_have_value(self.a)
        expect(self.field('completed_date')).to_have_value(self.old)
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#edit-preview')).to_contain_text('早期版本')
        self.page.locator('#edit-confirm-save').click()
        expect(self.page.locator('#editor')).not_to_be_visible()
        self.assertEqual(self.record(person,self.old)['completed_date'],self.old)
        self.assertEqual(self.record(person,self.recent)['completed_date'],'')

    def test_backfill_missing_department_preserves_selection_and_explains(self):
        self.edit()
        early=(date.fromisoformat(self.old)-timedelta(days=1)).isoformat()
        self.field('completed_date').fill(early)
        self.page.locator('#editor [name=_effective]').fill(early)
        self.page.locator('#editor-backfill').click()
        expect(self.page.locator('#editor button[type=submit]')).to_be_enabled()
        expect(self.field('department')).to_have_value(self.b)
        expect(self.page.locator('#form-error')).to_contain_text('尚未建档')
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#form-error')).to_contain_text('请先补齐')
        expect(self.page.locator('#edit-confirm')).not_to_be_visible()
        self.assertEqual(len(self.store.history('people',self.person)),2)

    def test_department_change_can_record_past_settlement_today(self):
        self.open_person_change('department')
        self.field('department').select_option(self.a)
        self.field('completed_date').fill(self.recent)
        expect(self.field('_effective')).to_have_value(self.now)
        expect(self.page.locator('#editor button[type=submit]')).to_be_enabled()
        expect(self.field('department')).to_have_value(self.a)
        self.submit()
        self.assertEqual(self.record(at=self.now)['completed_date'],self.recent)
        self.assertEqual(self.record(at=self.now)['department'],self.a)

    def test_past_settlement_submit_keeps_today_without_change_event(self):
        self.edit()
        self.page.locator('#editor [name=completed_date]').evaluate('(e,v)=>e.value=v',self.recent)
        self.page.locator('#editor button[type=submit]').click()
        expect(self.field('_effective')).to_have_value(self.now)
        expect(self.page.locator('#edit-confirm')).to_be_visible()
        self.page.locator('#edit-confirm-save').click()
        expect(self.page.locator('#editor')).not_to_be_visible()
        self.assertEqual(self.record(at=self.now)['completed_date'],self.recent)

    def test_settlement_date_visible_next_to_department(self):
        self.edit()
        field=self.page.locator('#editor [name=completed_date]')
        expect(field).to_be_visible()
        self.assertEqual(field.locator('xpath=ancestor::details').count(),0)
        expect(field.locator('..')).to_contain_text('正式定科日期')
        expect(field.locator('..')).to_contain_text('可早于本次生效日期')
        self.assertEqual(field.input_value(),self.old)

    def test_explicit_history_correction_shows_full_diff(self):
        self.page.evaluate("location.hash='data/people'")
        self.page.locator(f'[data-detail="people"][data-id="{self.person}"]').first.click()
        history=self.page.locator('#record-history details').last
        history.locator('summary').click()
        history.locator('[data-revert]').click()
        expect(self.page.locator('#editor')).to_be_visible()
        self.effective(self.now)
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#edit-preview')).to_contain_text('科室')
        expect(self.page.locator('#edit-preview')).to_contain_text('中级')
        expect(self.page.locator('#edit-preview')).to_contain_text(self.old)
        before=len(self.store.history('people',self.person))
        self.page.locator('#edit-confirm-back').click()
        self.page.once('dialog',lambda dialog:dialog.accept())
        self.page.locator('#editor [data-close=editor]').first.click()
        self.assertEqual(len(self.store.history('people',self.person)),before)

    def test_position_dropdown_optional_preserves_existing_value(self):
        self.edit()
        expect(self.field('position')).to_have_value('无')
        self.assertEqual(self.field('position').evaluate('(e)=>e.tagName'),'SELECT')
        self.assertFalse(self.field('position').evaluate('(e)=>e.required'))
        for value in ['科主任','副主任','主任助理','组长','科员']:
            self.assertEqual(self.field('position').locator(f'option[value="{value}"]').count(),1)
        self.field('position').select_option('')
        self.submit()
        self.assertEqual(self.record()['position'],'')
        self.assertFalse(self.store.view(self.now)['data']['people'][0]['needs_completion'])
        self.edit()
        self.field('position').select_option('科员')
        self.submit()
        self.assertEqual(self.record()['position'],'科员')

    def test_daily_manual_changes_keep_history(self):
        self.edit()
        self.field('department').select_option(self.a)
        self.field('grade').select_option('正高')
        self.field('title').fill('主任医师');self.field('position').select_option('组长')
        self.field('phone').fill('手工更新电话');self.submit()
        row=self.record()
        self.assertEqual((row['department'],row['grade'],row['position'],row['phone']),(self.a,'正高','组长','手工更新电话'))
        self.assertEqual(self.record(at=self.recent)['grade'],'副高')
        self.page.evaluate("location.hash='contacts'")
        expect(self.page.locator('#list-table')).to_contain_text('手工更新电话')
        self.asof(self.old)
        expect(self.page.locator('#list-table')).to_contain_text('旧号码')

    def test_existing_person_editor_prioritizes_common_fields_without_losing_archive(self):
        self.save('people',dict(self.record(),college='原院校',specialty='原专业'),self.recent,self.person)
        self.page.reload();self.edit()
        for key in ['department','title','grade','position','phone','short_phone']:
            expect(self.page.locator(f'#editor [name="{key}"]')).to_be_visible()
        expect(self.page.locator('#editor [name=college]')).not_to_be_visible()
        self.field('phone').fill('快捷维护电话');self.submit()
        self.assertEqual((self.record()['college'],self.record()['specialty']),('原院校','原专业'))
        self.assertEqual(self.record()['phone'],'快捷维护电话')
        self.edit();self.page.locator('#person-more summary').click()
        expect(self.page.locator('#editor [name=college]')).to_have_value('原院校')

    def test_new_person_and_settlement_keep_full_editor(self):
        self.page.evaluate("location.hash='data/people'")
        self.page.locator('[data-new=people]').first.click()
        expect(self.page.locator('#editor [name=college]')).to_be_visible()
        expect(self.page.locator('#editor [name=completed_date]')).to_be_visible()
        self.page.locator('#editor [data-close=editor]').first.click()
        self.page.locator(f'#list-table [data-detail=people][data-id="{self.person}"]').first.click()
        self.page.locator('#detail [data-settle]').click()
        expect(self.page.locator('#editor [name=completed_date]')).to_be_visible()

    def test_detail_back_restores_department_scope_and_list_filters(self):
        self.seed_members();self.page.reload()
        self.page.set_viewport_size(dict(width=1366,height=600))
        self.page.evaluate("location.hash='departments/list'")
        self.page.locator('#search').fill('外科');self.page.locator('#filter').select_option('临床')
        self.page.locator(f'#list-table [data-detail=departments][data-id="{self.b}"]').first.click()
        self.page.locator('[data-member-scope=off_duty]').click()
        archive=self.page.locator('#detail details.detail-section').filter(has=self.page.get_by_text('科室基本资料',exact=True))
        self.page.locator('[data-department-tab=archive]').click()
        archive.locator('summary').click()
        self.page.locator('[data-department-tab=people]').click()
        scroll=self.page.locator('#detail').evaluate('(d)=>{d.scrollTop=120;return d.scrollTop}')
        # Activate without Playwright scrolling the target before the app captures context.
        self.page.locator('#detail').get_by_role('button',name='测试医生',exact=True).first.evaluate('(button)=>button.click()')
        expect(self.page.locator('#detail')).to_have_js_property('scrollTop',0)
        expect(self.page.locator('#detail-back')).to_contain_text('外科')
        self.page.locator('#detail').evaluate('(d)=>d.scrollTop=d.scrollHeight')
        expect(self.page.locator('#detail-back')).to_be_in_viewport()
        self.page.locator('#detail-back').click()
        expect(self.page.locator('#detail-title')).to_have_text('外科')
        expect(self.page.locator('[data-member-scope=off_duty]')).to_have_class('active')
        expect(self.page.locator('#department-members .member-record')).to_have_count(1)
        expect(archive).to_have_attribute('open','')
        expect(self.page.locator('#detail')).to_have_js_property('scrollTop',scroll)
        self.page.locator('#detail [data-close]').click()
        expect(self.page.locator('#search')).to_have_value('外科')
        expect(self.page.locator('#filter')).to_have_value('临床')

    def test_detail_back_reads_saved_changes_and_clears_after_close(self):
        self.department()
        self.page.locator('#detail').get_by_role('button',name='测试医生',exact=True).first.click()
        self.page.locator('#detail [data-edit=people]').click()
        self.field('phone').fill('返回后新电话');self.submit()
        self.page.locator('#detail-back').click()
        expect(self.page.locator('#detail-title')).to_have_text('外科')
        expect(self.page.locator('#detail-content')).to_contain_text('返回后新电话')
        expect(self.page.locator('#detail-back')).not_to_be_visible()
        self.page.locator('#detail [data-close]').click();self.department(self.a)
        expect(self.page.locator('#detail-back')).not_to_be_visible()

    def test_detail_back_ignores_late_child_history(self):
        self.department();pending=[]
        pattern='**/api/history?entity=people&id='+self.person
        self.page.route(pattern,lambda route:pending.append(route),times=1)
        self.page.locator('#detail').get_by_role('button',name='测试医生',exact=True).first.click()
        for _ in range(40):
            if pending:break
            self.page.wait_for_timeout(25)
        self.assertEqual(len(pending),1)
        self.page.locator('#detail-back').click()
        expect(self.page.locator('#detail-title')).to_have_text('外科')
        with self.page.expect_response(lambda response:'/api/history?entity=people&id='+self.person in response.url):
            pending[0].continue_()
        self.page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
        expect(self.page.locator('#detail-title')).to_have_text('外科')
        expect(self.page.locator('#detail-back')).not_to_be_visible()

    def test_detail_back_late_parent_history_preserves_new_interaction(self):
        self.seed_members();self.page.reload()
        self.page.set_viewport_size(dict(width=1366,height=600));self.department()
        archive=self.page.locator('#detail details.detail-section').filter(has=self.page.get_by_text('科室基本资料',exact=True))
        self.page.locator('[data-department-tab=archive]').click()
        archive.locator('summary').click()
        self.page.locator('[data-department-tab=people]').click()
        self.page.locator('#detail').evaluate('(d)=>d.scrollTop=180')
        self.page.locator('#detail').get_by_role('button',name='测试医生',exact=True).first.click()
        pending=[]
        self.page.route('**/api/history?entity=departments&id='+self.b,lambda route:pending.append(route),times=1)
        self.page.locator('#detail-back').click()
        expect(self.page.locator('#detail-title')).to_have_text('外科')
        for _ in range(40):
            if pending:break
            self.page.wait_for_timeout(25)
        self.assertEqual(len(pending),1)
        self.page.locator('[data-department-tab=archive]').click()
        archive.locator('summary').click()
        self.page.locator('[data-department-tab=contacts]').click()
        self.page.locator('#detail').evaluate('(d)=>d.scrollTop=0')
        with self.page.expect_response(lambda response:'/api/history?entity=departments&id='+self.b in response.url):
            pending[0].continue_()
        self.page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
        expect(self.page.locator('#detail')).to_have_js_property('scrollTop',0)
        self.assertFalse(archive.evaluate('(d)=>d.open'))
        expect(self.page.locator('[data-department-tab=contacts]')).to_have_attribute('aria-pressed','true')

    def department(self,id=None):
        self.page.evaluate("location.hash='departments/list'")
        self.page.locator(f'#list-table [data-detail=departments][data-id="{id or self.b}"]').first.click()
        expect(self.page.locator('#detail')).to_be_visible()

    def seed_members(self):
        for number,grade in [('0002','中级'),('0003','')]:
            self.save('people',dict(employee_no=number,name='人员'+number,category='医生',department=self.b,
                position='无',status='在职',grade=grade),self.old)
        self.save('activities',dict(person=self.person,kind='进修',start=self.old,end=self.now,
            destination='院外进修',off_duty='脱岗',status='有效'),self.old)

    def seed_beds(self):
        self.w1=self.save('wards',dict(name='一病区',building='1号楼',floor='3层',status='启用',count_mode='床位明细'),self.old)
        self.w2=self.save('wards',dict(name='二病区',building='2号楼',floor='5层',status='启用',count_mode='数量台账'),self.old)
        self.save('allocations',dict(ward=self.w2,department=self.b,count=5),self.old)
        self.beds=[]
        for ward,numbers in [(self.w1,['101','102']),(self.w2,['201','202'])]:
            for number in numbers:
                self.beds.append(self.save('beds',dict(number=number,ward=ward,department=self.b,room='房间'+number),self.old))

    def test_department_members_and_grades(self):
        self.seed_members();self.page.reload();self.department()
        expect(self.page.locator('[data-member-scope=all]')).to_contain_text('3')
        expect(self.page.locator('[data-member-scope=off_duty]')).to_contain_text('1')
        expect(self.page.locator('[data-member-scope=on_duty]')).to_contain_text('2')
        expect(self.page.locator('#department-grades')).to_contain_text('待补充')
        self.page.locator('[data-member-scope=on_duty]').click()
        expect(self.page.locator('#department-members .member-record')).to_have_count(2)
        expect(self.page.locator('#department-members')).not_to_contain_text('测试医生')
        expect(self.page.locator('#department-grades [data-grade="副高"]')).to_contain_text('0')
        self.page.locator('[data-member-scope=off_duty]').click()
        expect(self.page.locator('#department-members .member-record')).to_have_count(1)
        expect(self.page.locator('#department-members')).to_contain_text('测试医生')

    def test_department_beds_grouped_and_incomplete(self):
        self.seed_beds();self.page.reload();self.department()
        expect(self.page.locator('[data-department-jump=beds]')).to_contain_text('7 张')
        self.page.locator('[data-department-jump=beds]').click()
        expect(self.page.locator('#department-beds')).to_be_in_viewport()
        expect(self.page.locator('#department-beds')).to_contain_text('开放床位 · 7 张')
        w1=self.page.locator(f'[data-bed-ward="{self.w1}"]')
        w2=self.page.locator(f'[data-bed-ward="{self.w2}"]')
        expect(w1).to_contain_text('101');expect(w1).not_to_contain_text('201')
        expect(w2).to_contain_text('201');expect(w2).not_to_contain_text('101')
        expect(w2).to_contain_text('待补齐 3 张')
        expect(w2).to_contain_text('2号楼')

    def test_department_empty_history_and_bed_navigation(self):
        self.seed_beds();self.page.reload();self.department(self.a)
        expect(self.page.locator('[data-member-scope=all]')).to_contain_text('0')
        expect(self.page.locator('#department-beds')).to_contain_text('0 张')
        self.page.locator('#detail [data-close]').click();self.department()
        self.page.locator('[data-department-tab=beds]').click()
        self.page.locator(f'[data-bed-ward="{self.w2}"] [data-bed-maintain]').click()
        expect(self.page.locator('#detail')).not_to_be_visible()
        expect(self.page.locator('#list-table')).to_contain_text('5')
        expect(self.page.locator('#list-table')).to_contain_text('二病区')
        self.save('beds',dict(self.store.current(self.now)['beds'][self.beds[0]],department=self.a),self.now,self.beds[0])
        self.asof(self.old);self.department()
        expect(self.page.locator('#department-beds')).to_contain_text('7 张')


    def seed_contacts(self):
        self.contact=self.save('contacts',dict(name='总值班',kind='公用',group='医务科',phone='固定电话-100',
            extra='夜间应急：短号800',status='启用'),self.old)
        self.linked=self.save('contacts',dict(name='医生关联项',kind='个人',person=self.person,status='启用',extra='专线用途'),self.old)

    def test_bulk_transfer_rebases_at_effective_date(self):
        self.asof(self.old)
        self.page.evaluate("location.hash='data/people'")
        self.page.locator(f'[data-select="{self.person}"]').check()
        self.page.locator('[data-action=bulk]').click()
        self.page.locator('#bulk-dept').select_option(self.a)
        self.page.locator('#bulk-date').fill(self.now)
        self.page.once('dialog',lambda dialog:dialog.accept())
        self.page.locator('#bulk-save').click()
        expect(self.page.locator('#utility')).not_to_be_visible()
        self.assertEqual(self.record()['department'],self.a)
        self.assertEqual(self.record()['grade'],'副高')
        self.assertEqual(self.record()['phone'],'新号码')

    def test_bulk_transfer_keeps_captured_date_during_delayed_read(self):
        self.asof(self.old)
        self.page.evaluate("location.hash='data/people'")
        self.page.locator(f'[data-select="{self.person}"]').check()
        self.page.locator('[data-action=bulk]').click()
        self.page.locator('#bulk-dept').select_option(self.a)
        self.page.locator('#bulk-date').fill(self.old)
        pending=[]
        self.page.route('**/api/state?date='+self.old,lambda route:pending.append(route),times=1)
        self.page.locator('#bulk-save').click()
        self.page.wait_for_timeout(100)
        self.assertEqual(len(pending),1)
        self.page.locator('#bulk-date').fill(self.now)
        dialogs=[]
        def accept(dialog):
            dialogs.append(dialog.message);dialog.accept()
        self.page.once('dialog',accept)
        pending[0].continue_()
        expect(self.page.locator('#utility')).not_to_be_visible()
        self.assertIn(self.old,dialogs[0])
        self.assertEqual(self.record()['grade'],'副高')
        self.assertEqual(self.record()['phone'],'新号码')
        self.assertEqual(self.record()['department'],self.b)

    def test_query_change_history_export_journey(self):
        from openpyxl import load_workbook
        self.seed_members();self.seed_beds();self.seed_contacts();self.page.reload()
        self.search('外科').locator(f'[data-detail=departments][data-id="{self.b}"]').click()
        expect(self.page.locator('[data-member-scope=all]')).to_contain_text('3')
        expect(self.page.locator('#department-beds')).to_contain_text('7 张')
        self.page.locator('#detail [data-close]').click()
        self.edit();self.field('department').select_option(self.a);self.field('phone').fill('手工电话');self.submit()
        self.page.evaluate("location.hash='beds'")
        self.page.locator(f'[data-select="{self.beds[0]}"]').check()
        self.page.locator('[data-action=bulk]').click();self.page.locator('#bulk-dept').select_option(self.a)
        self.page.locator('#bulk-date').fill(self.now)
        self.page.once('dialog',lambda d:d.accept());self.page.locator('#bulk-save').click()
        expect(self.page.locator('#utility')).not_to_be_visible()
        self.department(self.a)
        expect(self.page.locator('[data-member-scope=off_duty]')).to_contain_text('1')
        self.page.locator('#detail').get_by_role('button',name='测试医生',exact=True).first.click()
        self.page.locator('#detail [data-return]').first.click();self.submit()
        self.page.locator('#detail [data-close]').click();self.department(self.a)
        expect(self.page.locator('[data-member-scope=on_duty]')).to_contain_text('1')
        expect(self.page.locator('#department-beds')).to_contain_text('1 张')
        self.page.locator('#detail [data-close]').click()
        self.page.evaluate("location.hash='data/people'")
        self.page.locator('[data-new=people]').first.click()
        for key,value in dict(employee_no='0004',name='手工新增').items():self.field(key).fill(value)
        self.field('department').select_option(self.a);self.submit()
        self.assertEqual(len(self.store.current(self.now)['people']),4)
        self.asof(self.recent)
        self.page.locator('#filter').select_option(self.b)
        with self.page.expect_download() as dl:self.page.locator('[data-action=export]').click()
        file=Path(self.temp.name)/'history.xlsx';dl.value.save_as(file)
        wb=load_workbook(file);self.assertEqual(wb.active.max_row,4);wb.close()
        self.department(self.b)
        expect(self.page.locator('#department-beds')).to_contain_text('7 张')
        self.assertEqual(self.record(at=self.recent)['phone'],'新号码')

    def test_layout_screenshots(self):
        self.seed_members();self.seed_beds();self.seed_contacts();self.page.reload();self.department()
        output=Path(os.environ.get('WORKFLOW_SCREENSHOTS',str(Path(tempfile.gettempdir())/'medical-workflow-screenshots')))
        output.mkdir(parents=True,exist_ok=True)
        for width,height in [(1366,768),(1440,1050),(390,844)]:
            self.page.set_viewport_size(dict(width=width,height=height))
            self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            self.assertTrue(self.page.locator('#detail').evaluate('(d)=>d.scrollWidth<=d.clientWidth'))
            self.page.screenshot(path=str(output/f'department-{width}.png'))
            self.page.locator('[data-department-tab=beds]').click()
            self.page.locator('#department-beds').scroll_into_view_if_needed()
            self.page.screenshot(path=str(output/f'beds-{width}.png'))
            self.page.locator('[data-department-tab=people]').click()
        self.page.locator('#detail [data-close]').click();self.edit();self.field('phone').fill('核对电话号码')
        self.page.locator('#editor button[type=submit]').click();expect(self.page.locator('#edit-preview')).to_be_visible()
        for width,height in [(1366,768),(1440,1050),(390,844)]:
            self.page.set_viewport_size(dict(width=width,height=height))
            self.assertTrue(self.page.locator('#editor').evaluate('(d)=>d.scrollWidth<=d.clientWidth'))
            self.page.locator('#edit-preview').scroll_into_view_if_needed()
            self.page.screenshot(path=str(output/f'editor-{width}.png'))
        self.page.locator('#edit-confirm-back').click()
        self.page.once('dialog',lambda d:d.accept());self.page.locator('#editor [data-close=editor]').first.click()
        self.search('夜间')
        for width,height in [(1366,768),(1440,1050),(390,844)]:
            self.page.set_viewport_size(dict(width=width,height=height))
            self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            self.page.screenshot(path=str(output/f'search-{width}.png'),full_page=True)

    def search(self,text):
        if self.page.locator('#quick-contacts-dialog').count() and self.page.locator('#quick-contacts-dialog').is_visible():
            self.page.locator('#quick-contacts-dialog [data-close]').click()
        self.page.evaluate("location.hash='dashboard'")
        self.page.locator('#global-search').fill(text)
        return self.page.locator('#global-results')

    def test_functional_departments_directory_and_contact_scope(self):
        functional=self.save('departments',dict(name='医务科',aliases='医疗事务',category='职能',status='启用'),self.old)
        self.save('contacts',dict(name='总值班',kind='公用',department=functional,phone='10086',short_phone='600',status='启用'),self.old)
        self.page.reload();self.quick_contacts()
        expect(self.page.locator('.overview-departments')).not_to_contain_text('医务科')
        expect(self.page.locator('.stat').filter(has_text='启用科室').locator('strong')).to_contain_text('2')
        self.page.locator('#quick-contact-search').fill('医疗事务')
        expect(self.page.locator('#quick-contact-list')).to_contain_text('10086')
        self.page.evaluate("location.hash='departments'")
        expect(self.page.locator('.workspace-directory')).not_to_contain_text('医务科')
        self.page.evaluate("location.hash='departments/active'")
        expect(self.page.locator('#list-table')).not_to_contain_text('医务科')
        expect(self.page.locator('#row-count')).to_have_text('2 条记录')
        self.page.evaluate("location.hash='data/departments'")
        self.page.locator('#filter').select_option('职能')
        expect(self.page.locator('#list-table')).to_contain_text('医务科')
        self.page.locator(f'#list-table [data-detail="departments"][data-id="{functional}"]').first.click()
        expect(self.page.locator('#detail-content')).to_contain_text('10086')
        expect(self.page.locator('#department-navigation')).to_have_count(0)
        expect(self.page.locator('#detail-content')).not_to_contain_text('开放床位')
        self.page.keyboard.press('Escape')
        self.page.evaluate("location.hash='contacts'")
        self.page.locator('#search').fill('医疗事务')
        expect(self.page.locator('#list-table')).to_contain_text('10086')
        self.page.locator(f'#list-table [data-detail="departments"][data-id="{functional}"]').click()
        expect(self.page.locator('#detail-content')).to_contain_text('10086')
        self.page.keyboard.press('Escape')
        self.page.evaluate("location.hash='dashboard'")
        results=self.search('医疗事务')
        results.locator(f'[data-detail="departments"][data-id="{functional}"]').click()
        expect(self.page.locator('#detail-content')).to_contain_text('10086')
        expect(self.page.locator('#department-navigation')).to_have_count(0)
        for width in (1440,390):
            self.page.set_viewport_size({'width':width,'height':1050})
            self.assertTrue(self.page.locator('#detail').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'))
            self.page.screenshot(path=str(Path(tempfile.gettempdir())/f'medical-functional-{width}.png'))
        self.page.get_by_role('button',name='院内通讯录',exact=True).focus()
        self.page.keyboard.press('Enter')
        expect(self.page.locator('#detail')).not_to_be_visible()
        expect(self.page.locator('#list-table')).to_contain_text('10086')
        self.save('people',dict(self.record(),department=functional),self.now,self.person)
        self.save('departments',dict(name='医务科',category='职能',status='启用',director=self.person),self.now,functional)
        self.page.reload()
        self.page.locator(f'#list-table [data-detail="departments"][data-id="{functional}"]').first.click()
        expect(self.page.locator(f'#detail-content .details [data-detail="people"][data-id="{self.person}"]')).to_have_count(1)
        expect(self.page.locator('#department-navigation')).to_have_count(0)

    def test_public_contact_person_and_department_hierarchy(self):
        parent=self.save('departments',dict(name='总务科',aliases='后勤',category='职能',status='启用'),self.old)
        child=self.save('departments',dict(name='仓库',parent=parent,category='职能',status='启用'),self.old)
        self.save('contacts',dict(name='仓库电话',kind='公用',department=child,contact_name='测试联系人',short_phone='6322',status='启用'),self.old)
        self.page.reload()
        self.quick_contacts()
        self.page.locator('#quick-contact-search').fill('测试联系人')
        expect(self.page.locator('#quick-contact-list')).to_contain_text('6322')
        expect(self.page.locator('#quick-contact-list .quick-contact-name')).to_have_attribute('title','总务科 / 仓库')
        for q in ('总务科','后勤','仓库','测试联系人'):
            expect(self.search(q)).to_contain_text('6322')
        self.page.evaluate("location.hash='contacts'")
        self.page.locator('#filter').select_option(parent)
        expect(self.page.locator('#list-table')).to_contain_text('测试联系人')
        self.page.locator('[data-new="contacts"]').click()
        self.field('kind').select_option('公用')
        expect(self.page.locator('#contact-editor-help')).to_contain_text('联系人')
        expect(self.page.locator('#editor [name="person"]')).not_to_be_visible()
        self.field('name').fill('办公室')
        self.field('department').select_option(child)
        self.field('contact_name').fill('新联系人')
        self.field('short_phone').fill('8406')
        self.field('extra').fill('另一个电话：6317')
        for width in (1440,390):
            self.page.set_viewport_size({'width':width,'height':1050})
            self.assertTrue(self.page.locator('#editor').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'))
            self.page.screenshot(path=str(Path(tempfile.gettempdir())/f'medical-contact-editor-{width}.png'))
        self.page.set_viewport_size({'width':1440,'height':1050})
        self.submit()
        row=next(r for r in self.store.current(self.now)['contacts'].values() if r['name']=='办公室')
        self.assertEqual(row['contact_name'],'新联系人')
        self.assertEqual(row['department'],child)
        self.assertEqual(row['extra'],'另一个电话：6317')
        self.page.locator('#filter').select_option(parent)
        expect(self.page.locator('#list-table')).to_contain_text('新联系人')
        self.page.evaluate("location.hash='data/departments'")
        expect(self.page.locator('#list-table')).to_contain_text('总务科')
        self.page.locator(f'#list-table [data-edit="departments"][data-id="{child}"]').click()
        expect(self.field('parent')).to_have_value(parent)
        self.page.keyboard.press('Escape')
        self.page.evaluate("location.hash='dashboard'")
        self.search('总务科').locator(f'[data-detail="departments"][data-id="{parent}"]').click()
        expect(self.page.locator('#detail-content')).to_contain_text('6322')
        expect(self.page.locator('#detail-content')).to_contain_text('新联系人')
        self.page.keyboard.press('Escape')
        self.save('departments',dict(name='总务科',category='临床',status='启用'),self.now,parent)
        self.save('departments',dict(name='仓库',parent=parent,category='临床',status='启用'),self.now,child)
        self.page.reload()
        self.search('总务科').locator(f'[data-detail="departments"][data-id="{parent}"]').click()
        self.page.locator('#department-navigation [data-department-tab="contacts"]').click()
        expect(self.page.locator('#department-contacts')).to_contain_text('总务科 / 仓库')

    def test_search_functional_department_and_phone_purpose(self):
        self.seed_contacts();self.page.reload()
        for text in ['医务科','总值班','夜间']:
            results=self.search(text)
            expect(results).to_contain_text('固定电话-100')
            expect(results).to_contain_text('夜间应急')
        self.page.evaluate("location.hash='contacts'")
        self.page.locator('#search').fill('医务科')
        expect(self.page.locator('#list-table')).to_contain_text('固定电话-100')
        expect(self.page.locator('#list-table')).to_contain_text('夜间应急')

    def test_search_linked_phone_uses_view_date(self):
        self.seed_contacts();self.page.reload()
        result=self.search('测试医生')
        expect(result.locator(f'[data-detail=people][data-id="{self.person}"]')).to_have_count(1)
        expect(result).to_contain_text('新号码')
        self.asof(self.old)
        self.page.locator('#global-search').fill('0001')
        expect(self.page.locator('#global-results')).to_contain_text('旧号码')
        expect(self.page.locator('#global-results')).not_to_contain_text('新号码')

    def test_filtered_export_matches_visible_people_and_contacts(self):
        from openpyxl import load_workbook
        self.seed_members();self.seed_contacts();self.page.reload()
        self.page.evaluate("location.hash='data/people'")
        self.page.locator('#filter').select_option(self.b)
        self.page.locator('#grade-filter').select_option('中级')
        expect(self.page.locator('#row-count')).to_have_text('1 条记录')
        with self.page.expect_download() as dl:self.page.locator('[data-action=export]').click()
        file=Path(self.temp.name)/'people.xlsx';dl.value.save_as(file)
        wb=load_workbook(file);self.assertEqual(wb.active.max_row,2)
        self.assertEqual(wb.active['A2'].value,'0002');wb.close()
        self.page.evaluate("location.hash='contacts'")
        self.page.locator('#filter').select_option('医务科');self.page.locator('#search').fill('夜间')
        expect(self.page.locator('#row-count')).to_have_text('1 条记录')
        with self.page.expect_download() as dl:self.page.locator('[data-action=export]').click()
        file=Path(self.temp.name)/'contacts.xlsx';dl.value.save_as(file)
        wb=load_workbook(file);self.assertEqual(wb.active.max_row,2)
        self.assertEqual(wb.active['A2'].value,'总值班')
        self.assertEqual(wb['填写说明']['B1'].value,self.now);wb.close()


    def test_named_navigation_dialogs_and_keyboard_sort_focus(self):
        expect(self.page.get_by_role('link',name='返回全院总览')).to_be_visible()
        self.page.locator('#nav a[href="#data"]').click()
        expect(self.page.locator('#nav [aria-current="page"]')).to_have_text('数据管理')
        self.page.evaluate("location.hash='data/people'")
        sort=self.page.locator('[data-sort="name"]')
        sort.focus();sort.press('Enter')
        expect(self.page.locator('th[aria-sort="ascending"]')).to_contain_text('姓名')
        expect(self.page.locator('[data-sort="name"]')).to_be_focused()
        self.page.locator('[data-sort="name"]').press('Enter')
        expect(self.page.locator('th[aria-sort="descending"]')).to_contain_text('姓名')
        self.page.locator('[data-new="people"]').click()
        expect(self.page.get_by_role('dialog',name='新增人员')).to_be_visible()
        self.page.locator('#editor .close').click()
        self.page.locator(f'[data-detail="people"][data-id="{self.person}"]').first.click()
        expect(self.page.get_by_role('dialog',name='测试医生')).to_be_visible()
        self.page.locator('#detail [data-close]').click()
        self.page.evaluate("location.hash='data/exchange'")
        self.page.locator('[data-import="people"]').click()
        expect(self.page.get_by_role('dialog',name='导入人员')).to_be_visible()

    def test_skip_to_content_keeps_route_and_search(self):
        self.page.evaluate("location.hash='data/people'")
        self.page.locator('#search').fill('测试医生')
        self.page.locator('.skip-link').focus()
        self.page.locator('.skip-link').press('Enter')
        expect(self.page).to_have_url(self.url+'/#data/people')
        expect(self.page.locator('#main-content')).to_be_focused()
        expect(self.page.locator('#search')).to_have_value('测试医生')

    def test_mobile_data_section_picker_preserves_all_sections(self):
        self.page.set_viewport_size({'width':390,'height':844})
        self.page.evaluate("location.hash='data/people'")
        expect(self.page.locator('#list-table')).to_be_visible()
        self.page.locator('[data-cockpit-menu]').click()
        self.page.locator('#nav a[href="#data"]').click()
        expect(self.page.locator('[data-import="people"]')).to_be_visible()
        expect(self.page.locator('#nav [aria-current="page"]')).to_have_text('数据管理')
        self.page.locator('[data-cockpit-menu]').click()
        self.page.locator('#nav a[href="#data/people"]').click()
        expect(self.page.locator('#nav [aria-current="page"]')).to_have_text('人员管理')
        expect(self.page.locator('#list-table')).to_be_visible()
        expect(self.page.locator('[data-new="people"]')).to_be_visible()

    def test_manual_maintenance_exchange_and_dated_confirmation(self):
        self.page.evaluate("location.hash='data/people'")
        self.page.wait_for_selector('#list-table')
        self.assertEqual(self.page.locator('#actions [data-import]').count(),0)
        self.page.locator('#actions [data-go="data/exchange"]').click()
        expect(self.page.locator('[data-import="people"]')).to_be_visible()
        self.asof(self.old)
        self.edit()
        self.field('phone').fill('待核对号码')
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#edit-preview')).to_contain_text('查看日期：'+self.old)
        expect(self.page.locator('#edit-preview')).to_contain_text('本次生效日期：'+self.now)
        # Preflight must remain read-only until the second confirmation.
        self.assertEqual(self.record()['phone'],'新号码')

    def test_bed_adjustment_returns_to_selected_department(self):
        ward=self.save('wards',dict(name='测试病区',building='一号楼',floor='2层',count_mode='床位明细',status='启用'),self.old)
        self.save('beds',dict(number='B001',ward=ward,department=self.b),self.old)
        self.page.reload();self.page.wait_for_selector('#global-search')
        self.page.evaluate("location.hash='departments'")
        self.page.locator(f'[data-workspace-department="{self.b}"]').click()
        self.page.locator('.workspace-tabs [data-workspace-tab="beds"]').click()
        self.page.locator('#workspace-pane [data-bed-maintain]').click()
        expect(self.page.locator('#filter')).to_have_value(ward)
        expect(self.page.locator('#row-count')).to_have_text('1 条记录')
        self.page.locator('[data-return-department]').click()
        expect(self.page.locator('#workspace-title')).to_have_text('外科')
        expect(self.page.locator('#workspace-bed-total')).to_have_text('1 张')


    def open_person_change(self,kind):
        self.page.evaluate("location.hash='data/people'")
        self.page.locator(f'[data-detail="people"][data-id="{self.person}"]').first.click()
        self.page.locator(f'[data-person-change="{kind}"]').click()
        expect(self.page.locator('#editor')).to_be_visible()

    def test_person_change_department_uses_today_baseline_and_keeps_archive(self):
        self.asof(self.old)
        self.open_person_change('department')
        expect(self.field('department')).to_have_value(self.b)
        expect(self.field('department')).to_be_focused()
        expect(self.field('_effective')).to_have_value(self.now)
        expect(self.page.locator('#person-more')).not_to_have_attribute('open','')
        self.field('department').select_option(self.a)
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#edit-preview')).to_contain_text('外科')
        expect(self.page.locator('#edit-preview')).to_contain_text('内科')
        self.assertEqual(self.record()['department'],self.b)
        self.page.locator('#edit-confirm-save').click()
        expect(self.page.locator('#editor')).not_to_be_visible()
        row=self.record()
        self.assertEqual(row['department'],self.a)
        self.assertEqual((row['grade'],row['phone']),('副高','新号码'))
        self.assertEqual(self.record(at=self.recent)['department'],self.b)

    def test_person_change_professional_reloads_date_without_losing_mode(self):
        self.open_person_change('professional')
        expect(self.field('title')).to_be_focused()
        self.field('title').fill('主任医师')
        self.field('grade').select_option('正高')
        self.field('position').select_option('主任助理')
        self.effective(self.recent,keep=True)
        expect(self.field('title')).to_be_visible()
        expect(self.field('title')).to_have_value('主任医师')
        self.submit()
        row=self.record()
        self.assertEqual((row['title'],row['grade'],row['position']),('主任医师','正高','主任助理'))
        self.assertEqual(row['phone'],'新号码')
        self.assertEqual(row['department'],self.b)
        self.assertEqual(self.record(at=self.old)['title'],'主治医师')

    def test_person_change_retirement_keeps_history_and_no_preset(self):
        self.open_person_change('status')
        expect(self.field('status')).to_have_value('在职')
        expect(self.field('status')).to_be_focused()
        self.field('status').select_option('退休')
        self.submit()
        self.assertEqual(self.record()['status'],'退休')
        self.assertEqual(self.record()['phone'],'新号码')
        self.assertEqual(self.record(at=self.old)['status'],'在职')
        self.assertEqual(self.store.view(self.now)['stats']['people'],0)

    def test_person_change_director_retirement_refused_without_writes(self):
        self.save('departments',dict(self.store.current(self.now)['departments'][self.b],director=self.person),self.now,self.b)
        self.page.reload();self.page.wait_for_selector('#global-search')
        before=len(self.store.history())
        self.open_person_change('status')
        self.field('status').select_option('离职')
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#form-error')).to_contain_text('负责人')
        self.assertEqual(self.record()['status'],'在职')
        self.assertEqual(len(self.store.history()),before)

    def test_person_change_invalid_folded_field_is_revealed(self):
        self.open_person_change('department')
        self.field('employee_no').fill('')
        self.page.locator('#person-more summary').click()
        self.page.locator('#editor button[type=submit]').click()
        expect(self.page.locator('#editor [name="employee_no"]')).to_be_visible()
        expect(self.page.locator('#editor [name="employee_no"]')).to_be_focused()
        self.assertEqual(self.record()['employee_no'],'0001')


if __name__=='__main__':
    unittest.main()
