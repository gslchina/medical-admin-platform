"""Search acceptance against temporary synthetic data, never production records."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from browser_workflow import WorkflowBrowser
from playwright.sync_api import expect

# Reuse the browser/server fixture without inheriting its 93 test methods.
class SearchBrowser(unittest.TestCase):
    setUpClass=classmethod(WorkflowBrowser.setUpClass.__func__)
    tearDownClass=classmethod(WorkflowBrowser.tearDownClass.__func__)
    setUp=WorkflowBrowser.setUp
    tearDown=WorkflowBrowser.tearDown
    save=WorkflowBrowser.save
    asof=WorkflowBrowser.asof
    record=WorkflowBrowser.record
    quick_contacts=WorkflowBrowser.quick_contacts

    def test_global_groups_more_and_inactive_sources(self):
        for i in range(46):
            self.save('people',dict(employee_no=f'S{i:03}',name=f'合成查号人员{i:02}',category='医生',department=self.a,position='无',status='在职'),self.old)
        self.save('contacts',dict(name='旧记录',person=self.person,kind='个人',extra='停用用途8888',status='停用'),self.old)
        self.page.reload()
        search=self.page.locator('#global-search')
        search.fill('合成查号')
        group=self.page.locator('[data-search-group=people]')
        expect(group.locator('.search-result')).to_have_count(5)
        expect(group.locator('h4')).to_contain_text('46')
        for count in (15,25,35,45,46):
            group.locator('[data-search-more]').click()
            expect(group.locator('.search-result')).to_have_count(count)
        expect(group.locator('[data-search-more]')).to_have_count(0)
        search.fill('停用用途')
        expect(self.page.locator('#global-results')).to_contain_text('没有匹配结果')
        self.page.locator('#search-include-inactive').check()
        expect(self.page.locator('#global-results')).to_contain_text('停用用途8888')
        expect(self.page.locator('#global-results')).to_contain_text('停用联系方式')
        self.page.locator('#search-include-inactive').uncheck()
        search.fill('测试医生')
        expect(self.page.locator('[data-search-group=people] .search-result')).to_have_count(1)
        expect(self.page.locator('#global-results')).to_contain_text('新号码')
        expect(self.page.locator('#global-results')).not_to_contain_text('8888')
        self.asof(self.old)
        expect(self.page.locator('#global-results')).to_contain_text('旧号码')

    def test_quick_all_public_contacts_combined_keywords_and_copy(self):
        for i in range(14):
            self.save('contacts',dict(name=f'合成应急电话{i:02}',kind='公用',department=self.a,contact_name='合成联系人',phone=f'021-8000{i:04}',extra='夜间应急',status='启用'),self.old)
        self.page.reload();self.quick_contacts()
        expect(self.page.locator('#quick-contact-list .quick-contact-row')).to_have_count(14)
        search=self.page.locator('#quick-contact-search')
        search.fill('内科 夜间')
        expect(self.page.locator('#quick-contact-list .quick-contact-row')).to_have_count(10)
        self.page.locator('[data-quick-more]').click()
        expect(self.page.locator('#quick-contact-list .quick-contact-row')).to_have_count(14)
        new_name=self.page.locator('#quick-contact-list .quick-contact-name').nth(10)
        expect(new_name).to_be_focused()
        self.assertLessEqual(new_name.bounding_box()['y']+new_name.bounding_box()['height'],self.page.locator('#quick-contact-list').bounding_box()['y']+self.page.locator('#quick-contact-list').bounding_box()['height']+1)
        expect(self.page.locator('[data-quick-more]')).to_have_count(0)
        search.fill('021 80000000')
        expect(self.page.locator('#quick-contact-list .quick-contact-row')).to_have_count(1)
        self.page.evaluate("navigator.clipboard.writeText=async text=>{window.copiedSearchNumber=text}")
        self.page.locator('[data-quick-copy]').click()
        self.assertEqual(self.page.evaluate('window.copiedSearchNumber'),'021-80000000')
        self.page.locator('#quick-contacts-dialog [data-close]').click()
        self.quick_contacts();expect(search).to_have_value('021 80000000')
        self.assertEqual(self.errors,[])

    def test_search_ime_date_reset_and_responsive(self):
        for i in range(16):
            self.save('people',dict(employee_no=f'L{i:03}',name=f'合成超长人员姓名测试{i:02}',category='医生',department=self.a,position='无',status='在职',phone='021-12345678901234567890',notes='夜间应急联系用途完整保留'),self.old)
        self.page.reload();search=self.page.locator('#global-search')
        search.fill('合成超长')
        self.page.locator('[data-search-more=people]').click()
        expect(self.page.locator('.search-result')).to_have_count(15)
        expect(self.page.locator('.search-result').nth(5).locator('[data-detail=people]')).to_be_focused()
        self.asof(self.old)
        expect(self.page.locator('.search-result')).to_have_count(5)
        search=self.page.locator('#global-search');search.focus()
        search.dispatch_event('compositionstart')
        search.evaluate("e=>{e.value='没有此人';e.dispatchEvent(new InputEvent('input',{bubbles:true,isComposing:true}))}")
        expect(self.page.locator('.search-result')).to_have_count(5)
        search.dispatch_event('compositionend')
        expect(self.page.locator('#global-results')).to_contain_text('没有匹配结果')
        expect(search).to_be_focused()
        search.fill('内科 合成超长')
        output=Path(__file__).resolve().parents[1]/'docs/reviews/search-20261113'
        output.mkdir(parents=True,exist_ok=True)
        for width in (1440,390):
            self.page.set_viewport_size(dict(width=width,height=1000))
            self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            self.page.screenshot(path=str(output/f'global-long-{width}.png'),full_page=False)
        self.quick_contacts();self.page.locator('#quick-contact-search').fill('内科 合成超长')
        for width in (1440,390):
            self.page.set_viewport_size(dict(width=width,height=1000))
            self.assertTrue(self.page.locator('#quick-contacts-dialog').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'))
            self.page.screenshot(path=str(output/f'quick-long-{width}.png'),full_page=False)

    def test_extra_punctuation_is_not_a_copyable_number(self):
        self.save('contacts',dict(name='合成分隔符用途',kind='公用',phone='6000',extra='---',status='启用'),self.old)
        self.page.reload();self.quick_contacts()
        row=self.page.locator('#quick-contact-list .quick-contact-row').filter(has_text='合成分隔符用途')
        expect(row.locator('[data-quick-copy]')).to_have_count(1)
        expect(row.locator('.quick-contact-extra')).to_have_text('---')

    def test_search_examples_group_ties_and_merged_numbers(self):
        person=self.save('people',dict(employee_no='SR001',name='合成示例医生',category='医生',department=self.a,position='无',status='在职',phone='021-12345678',short_phone='6001'),self.old)
        self.save('contacts',dict(name='合成示例医生',kind='个人',person=person,extra='夜间联系：7000',status='启用'),self.old)
        self.save('contacts',dict(name='内科值班室',kind='公用',department=self.a,contact_name='合成联系人',phone='021-80001234',short_phone='6200',extra='夜间应急',status='启用'),self.old)
        self.page.reload()
        output=Path(__file__).resolve().parents[1]/'docs/reviews/search-20261113'
        output.mkdir(parents=True,exist_ok=True)
        for width in (1440,390):
            self.page.set_viewport_size(dict(width=width,height=1000))
            self.page.screenshot(path=str(output/f'overview-{width}.png'),full_page=True)
        self.page.locator('#global-search').fill('合成示例医生')
        row=self.page.locator('[data-search-group=people] .search-result')
        expect(row).to_have_count(1)
        expect(row.locator('.phone').filter(has_text='021-12345678')).to_have_count(1)
        expect(row).to_contain_text('夜间联系：7000')
        self.page.locator('#global-search').fill('内科')
        for width in (1440,390):
            self.page.set_viewport_size(dict(width=width,height=1000))
            self.page.screenshot(path=str(output/f'global-{width}.png'),full_page=False)
        self.quick_contacts();self.page.locator('#quick-contact-search').fill('内科 夜间')
        expect(self.page.locator('#quick-contact-list .quick-contact-row')).to_have_count(2)
        expect(self.page.locator('#quick-contact-list .quick-contact-name').first).to_have_text('内科值班室')
        for width in (1440,390):
            self.page.set_viewport_size(dict(width=width,height=1000))
            self.page.screenshot(path=str(output/f'quick-{width}.png'),full_page=False)

    def test_pinyin_clear_and_global_copy(self):
        person=self.save('people',dict(employee_no='PY001',name='张三',category='医生',department=self.a,position='无',status='在职',phone='021-12345678',short_phone='6001'),self.old)
        self.page.reload()
        search=self.page.locator('#global-search')
        search.fill('nk zs')
        row=self.page.locator('[data-search-group=people] .search-result')
        expect(row).to_contain_text('张三')
        expect(row).to_contain_text('首字母')
        output=Path(__file__).resolve().parents[1]/'docs/reviews/search-pinyin-20261113'
        output.mkdir(parents=True,exist_ok=True)
        for width in (1440,390):
            self.page.set_viewport_size(dict(width=width,height=1000))
            self.assertTrue(self.page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            self.page.screenshot(path=str(output/f'global-{width}.png'),full_page=False)
        self.page.evaluate("navigator.clipboard.writeText=async text=>{window.searchCopied=text}")
        row.locator('[data-search-copy="6001"]').click()
        self.assertEqual(self.page.evaluate('window.searchCopied'),'6001')
        expect(self.page.locator('#toast')).to_contain_text('已复制')
        self.page.evaluate("() => {navigator.clipboard.writeText=async()=>{throw Error('denied')}}")
        row.locator('[data-search-copy="021-12345678"]').click()
        expect(self.page.locator('#toast')).to_contain_text('手动选择号码 021-12345678')
        self.page.locator('[data-clear-search=global-search]').click()
        expect(search).to_be_empty();expect(search).to_be_focused()
        expect(self.page.locator('#global-results')).to_be_empty()
        expect(self.page.locator('[data-clear-search=global-search]')).not_to_be_visible()
        self.page.locator('#toast').evaluate("e=>e.classList.add('hidden')")
        self.quick_contacts();quick=self.page.locator('#quick-contact-search');quick.fill('neike zhangsan')
        expect(self.page.locator('#quick-contact-list')).to_contain_text('张三')
        for width in (1440,390):
            self.page.set_viewport_size(dict(width=width,height=1000))
            self.assertTrue(self.page.locator('#quick-contacts-dialog').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'))
            self.page.screenshot(path=str(output/f'quick-{width}.png'),full_page=False)
        self.page.locator('[data-clear-search=quick-contact-search]').click()
        expect(quick).to_be_empty();expect(quick).to_be_focused()

    def test_session_cache_refreshes_after_date_and_save(self):
        self.page.reload();search=self.page.locator('#global-search');search.fill('csys')
        expect(self.page.locator('#global-results')).to_contain_text('新号码')
        self.asof(self.old)
        expect(self.page.locator('#global-results')).to_contain_text('旧号码')
        self.save('people',dict(self.record(at=self.old),phone='缓存更新号码'),self.old,self.person)
        self.page.evaluate('refresh()')
        expect(self.page.locator('#global-results')).to_contain_text('缓存更新号码')
        expect(self.page.locator('#global-results')).not_to_contain_text('旧号码')

    def test_search_overlay_never_moves_dashboard_cards(self):
        for i in range(20):
            self.save('people',dict(employee_no=f'LAY{i:03}',name=f'合成布局医生{i:02}',category='医生',department=self.a,position='无',status='在职',phone='021-12345678'),self.old)
        self.page.reload()
        geometry="""()=>({cards:[...document.querySelectorAll('.workspace-stats > .stat,.cockpit-principal')].map(e=>{let x=0,y=0,node=e;while(node){x+=node.offsetLeft;y+=node.offsetTop;node=node.offsetParent;}return [x,y,e.offsetWidth,e.offsetHeight]}),search:document.querySelector('.quick-search').getBoundingClientRect().height})"""
        output=Path(__file__).resolve().parents[1]/'docs/reviews/search-overlay-20261113'
        output.mkdir(parents=True,exist_ok=True)
        for width in (1440,1024,768,390):
            self.page.set_viewport_size(dict(width=width,height=1000))
            search=self.page.locator('#global-search');search.fill('')
            self.page.evaluate('scrollTo(0,0)')
            before=self.page.evaluate(geometry)
            search.fill('合成布局')
            self.assertEqual(self.page.evaluate(geometry),before)
            popup=self.page.locator('#global-search-popover')
            expect(popup).to_be_visible()
            box,control=popup.bounding_box(),search.bounding_box()
            self.assertAlmostEqual(box['x'],control['x'],delta=1)
            self.assertAlmostEqual(box['width'],control['width'],delta=1)
            self.assertAlmostEqual(box['y'],control['y']+control['height']+6,delta=1)
            self.assertLessEqual(box['height'],360)
            self.page.locator('[data-search-more=people]').click()
            self.assertEqual(self.page.evaluate(geometry),before)
            self.assertTrue(self.page.locator('#global-results').evaluate('(e)=>e.scrollHeight>e.clientHeight'))
            self.page.locator('#search-include-inactive').check()
            self.assertEqual(self.page.evaluate(geometry),before)
            search.fill('没有此布局结果')
            self.assertEqual(self.page.evaluate(geometry),before)
            search.fill('合成布局')
            self.page.screenshot(path=str(output/f'global-{width}.png'),full_page=False)
            self.page.keyboard.press('Escape')
            expect(popup).not_to_be_visible();expect(search).to_have_value('合成布局');expect(search).to_be_focused()
            search.click();expect(popup).to_be_visible()
            search.press('ArrowDown')
            expect(self.page.locator('#global-results [data-detail]').first).to_be_focused()
            self.assertLessEqual(popup.bounding_box()['y']+popup.bounding_box()['height'],self.page.viewport_size['height']-7)
            self.page.locator('.workspace-stats button').first.focus();expect(popup).not_to_be_visible()
            search.click()
            expect(popup).to_be_visible()
            # The page title is below the top-bar overlay. Click uncovered page padding.
            box=popup.bounding_box()
            self.page.mouse.click(width-4,box['y']+box['height']+12)
            expect(popup).not_to_be_visible()
            expect(search).to_have_value('合成布局')
            self.assertEqual(self.page.evaluate(geometry),before)
            search.click();self.page.locator('[data-search-results-close]').click()
            expect(popup).not_to_be_visible();expect(search).to_be_focused()
            self.page.locator('[data-clear-search=global-search]').click()
            self.assertEqual(self.page.evaluate(geometry),before)
            expect(popup).not_to_be_visible()

    def test_search_overlay_stays_visible_in_short_viewport(self):
        for width,height in ((390,300),(768,400)):
            self.page.set_viewport_size(dict(width=width,height=height))
            search=self.page.locator('#global-search');search.fill('测试')
            popup=self.page.locator('#global-search-popover')
            expect(popup).to_be_visible()
            box=popup.bounding_box()
            self.assertGreaterEqual(box['y'],0)
            self.assertLessEqual(box['y']+box['height'],height)
            expect(search).to_be_focused()
            self.page.keyboard.press('Escape');expect(popup).not_to_be_visible()

if __name__=='__main__':
    unittest.main(defaultTest='SearchBrowser')
