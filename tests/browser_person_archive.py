"""Saved staff remain searchable outside the duty and in-service rosters."""
import unittest
from datetime import date, timedelta
from threading import Event
from unittest.mock import patch

from playwright.sync_api import expect
import browser_workflow


class StaffArchive(unittest.TestCase):
    setUpClass = classmethod(browser_workflow.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(browser_workflow.WorkflowBrowser.tearDownClass.__func__)
    setUp = browser_workflow.WorkflowBrowser.setUp
    tearDown = browser_workflow.WorkflowBrowser.tearDown
    save = browser_workflow.WorkflowBrowser.save
    asof = browser_workflow.WorkflowBrowser.asof
    record = browser_workflow.WorkflowBrowser.record

    def test_legacy_person_route_while_state_pending_keeps_last_destination(self):
        arrived, release = Event(), Event()
        handler = self.server.RequestHandlerClass
        original = handler.do_GET

        def hold_snapshot(request):
            if request.path.startswith('/api/state?'):
                arrived.set()
                release.wait(10)
            original(request)

        loc = self.page.locator
        with patch.object(handler,'do_GET',hold_snapshot):
            try:
                self.page.reload()
                self.page.evaluate("location.hash='data/people'")
                self.assertTrue(arrived.wait(3))
                expect(loc('#page-title')).to_have_text('人员管理',timeout=1500)
                expect(loc('#content [role=status]')).to_contain_text('正在读取')
                expect(loc('#actions button')).to_have_count(0)
                expect(loc('#asof')).not_to_be_visible()
                self.page.evaluate("location.hash='people/training'")
                expect(loc('#page-title')).to_have_text('业务培训',timeout=1500)
                self.page.evaluate("location.hash='data/people/on-duty'")
                expect(loc('#page-title')).to_have_text('人员管理',timeout=1500)
            finally:
                release.set()
        expect(loc('#status-filter')).to_have_value('目前在岗')
        expect(loc('#asof')).to_be_visible()
        expect(loc('#list-table tbody tr')).to_have_count(1)
        expect(loc('#list-table')).to_contain_text('测试医生')
        expect(loc('#training-list')).to_have_count(0)

    def test_person_deep_link_can_retry_failed_startup_without_losing_route(self):
        loc = self.page.locator
        self.page.route('**/api/bootstrap',lambda route:route.fulfill(
            status=503,content_type='application/json',body='{"error":"synthetic startup failure"}'),times=1)
        self.page.goto(self.url+'/?synthetic#people')
        expect(loc('#content')).to_contain_text('synthetic startup failure')
        expect(loc('#page-title')).to_have_text('人员管理',timeout=1500)
        expect(loc('#actions button')).to_have_count(0)
        loc('#content [data-retry-startup]').click()
        expect(loc('#list-table')).to_contain_text('测试医生')
        self.assertEqual(self.page.evaluate('location.hash'),'#people')

    def on_duty(self):
        self.page.locator('.workspace-stats [data-go="data/people/on-duty"]').click()
        expect(self.page.locator('#list-table tbody tr')).to_have_count(1)

    def change_status(self, status):
        loc = self.page.locator
        self.on_duty()
        loc('#list-table [data-detail=people]').first.click()
        loc('#detail [data-person-change=status]').click()
        loc('#editor [name=status]').select_option(status)
        loc('#editor button[type=submit]').click()
        loc('#edit-confirm-save').click()
        expect(loc('#editor')).not_to_be_visible()
        expect(loc('#row-count')).to_contain_text('0 条记录')
        if loc('#detail').is_visible():
            self.page.keyboard.press('Escape')
        self.assertEqual(self.record()['status'], status)
        self.assertEqual(self.record(at=self.recent)['status'], '在职')
        self.assertEqual(self.store.view(self.now)['stats']['people'], 0)
        self.assertEqual(self.store.view(self.recent)['stats']['people'], 1)
        loc('#search').fill('0001')

    def test_retired_doctor_history_is_searchable_after_status_edit(self):
        self.change_status('退休')
        loc = self.page.locator
        self.assertEqual(loc('#status-filter').input_value(), '目前在岗')
        loc('#status-filter').select_option('退休')
        self.assertEqual(loc('#row-count').inner_text(), '1 条记录')
        expect(self.page).to_have_url(self.url+'/#data/people')
        expect(loc('#search')).to_have_value('0001')
        loc('#list-table [data-detail=people]').first.click()
        expect(loc('#record-history summary')).to_have_count(3)
        expect(loc('#record-history summary').first).to_contain_text('退休')
        self.page.keyboard.press('Escape')
        loc('#status-filter').select_option('')
        expect(loc('#list-table')).to_contain_text('测试医生')
        self.asof(self.recent)
        expect(loc('#list-table')).to_contain_text('在职')
        self.asof(self.now)
        expect(loc('#list-table')).to_contain_text('退休')
        self.page.evaluate("location.hash='dashboard'")
        loc('#global-search').fill('0001')
        expect(loc('[data-search-group=people] .search-result')).to_have_count(0)
        loc('#search-include-inactive').check()
        expect(loc('[data-search-group=people] .search-result')).to_have_count(1)

    def test_resigned_doctor_clear_filters_keeps_number_and_does_not_offer_duplicate(self):
        self.change_status('离职')
        loc = self.page.locator
        loc('#filter').select_option(self.a)
        loc('#grade-filter').select_option('中级')
        self.assertNotIn('新增', loc('#list-table').inner_text())
        loc('#list-table [data-find-all-people]').click()
        expect(loc('#search')).to_have_value('0001')
        expect(loc('#search')).to_be_focused()
        for selector in ('#status-filter', '#filter', '#grade-filter'):
            expect(loc(selector)).to_have_value('')
        expect(loc('#list-table')).to_contain_text('离职')
        loc('#status-filter').select_option('离职')
        expect(loc('#list-table tbody tr')).to_have_count(1)
        loc('#search').fill('不存在的工号')
        expect(loc('#list-table [data-new]')).to_have_count(0)

    def test_departure_date_uses_effective_status_after_same_day_correction(self):
        start = (date.fromisoformat(self.now)-timedelta(days=60)).isoformat()
        future = (date.fromisoformat(self.now)+timedelta(days=10)).isoformat()
        retired = dict(self.record(at=self.old),status='退休')
        self.save('people', retired, start, self.person)
        # The original change at self.recent is superseded by this same-day correction.
        self.save('people', dict(retired,department=self.b),self.recent,self.person)
        self.save('people', dict(self.record(),phone='新号码'),self.now,self.person)
        self.save('people', dict(self.record(),status='退休返聘'),future,self.person)
        self.page.reload()
        self.page.evaluate("location.hash='data/people'")
        loc = self.page.locator
        loc('#list-table [data-detail=people]').first.click()
        expect(loc('#person-status-since')).to_have_text('退休状态生效日 '+start,timeout=1800)
        self.page.keyboard.press('Escape')
        self.asof(self.old)
        loc('#list-table [data-detail=people]').first.click()
        expect(loc('#person-current')).to_contain_text('在职')
        expect(loc('#person-status-since')).to_have_count(0)
        self.page.keyboard.press('Escape')
        self.asof(future)
        loc('#list-table [data-detail=people]').first.click()
        expect(loc('#person-current')).to_contain_text('退休返聘')
        expect(loc('#person-status-since')).to_have_count(0)

    def test_already_left_at_first_record_does_not_claim_exact_date_of_departure(self):
        self.save('people',dict(employee_no='0009',name='合成既往离职人员',category='医生',
                               department=self.b,status='离职'),self.old)
        self.page.reload()
        self.page.evaluate("location.hash='data/people/active'")
        loc = self.page.locator
        loc('#search').fill('0009')
        loc('#status-filter').select_option('离职')
        loc('#list-table [data-detail=people]').first.click()
        expect(loc('#person-status-since')).to_have_text('首条档案已为离职（'+self.old+'）',timeout=1800)

    def test_on_duty_and_employed_coverage_stay_distinct(self):
        self.save('people', dict(self.record(), status='退休返聘'), self.now, self.person)
        away = self.save('people', dict(employee_no='0002', name='脱岗医生', category='医生',
                                        department=self.b, status='在职'), self.old)
        self.save('activities', dict(person=away, kind='外派', destination='合成地点',
                                     start=self.old, end=self.now, off_duty='脱岗', status='有效'), self.old)
        self.save('people', dict(employee_no='0003', name='离职医生', category='医生',
                                 department=self.b, status='离职'), self.old)
        self.page.reload()
        self.on_duty()
        loc = self.page.locator
        expect(loc('#list-table')).to_contain_text('退休返聘')
        loc('#status-filter').select_option('在职')
        self.assertEqual(loc('#list-table tbody tr').count(), 2)
        loc('#status-filter').select_option('目前在岗')
        expect(loc('#list-table tbody tr')).to_have_count(1)
        loc('#status-filter').select_option('')
        expect(loc('#list-table tbody tr')).to_have_count(3)
