"""Personnel reminders and navigation use synthetic, dated versions only."""
import unittest
from datetime import date, timedelta

from playwright.sync_api import expect
import browser_workflow


class PersonnelWorkspace(unittest.TestCase):
    setUpClass = classmethod(browser_workflow.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(browser_workflow.WorkflowBrowser.tearDownClass.__func__)
    setUp = browser_workflow.WorkflowBrowser.setUp
    tearDown = browser_workflow.WorkflowBrowser.tearDown
    save = browser_workflow.WorkflowBrowser.save
    asof = browser_workflow.WorkflowBrowser.asof
    record = browser_workflow.WorkflowBrowser.record

    def day(self, n):
        return (date.fromisoformat(self.now)+timedelta(days=n)).isoformat()

    def person_row(self, number, **overrides):
        row = dict(employee_no=number, name='合成人员'+number, category='医生',
                   department='__unassigned__', status='在职')
        row.update(overrides)
        return self.save('people', row, self.old)

    def stage(self, person, start, end, **overrides):
        row = dict(person=person, department=self.a, start=self.day(start), end=self.day(end), status='有效')
        row.update(overrides)
        return self.save('rotations',row,self.old)

    def away(self, person, start, end, **overrides):
        row=dict(person=person,kind='外派',destination='合成支援点',start=self.day(start),
                 end=self.day(end),off_duty='脱岗',status='有效')
        row.update(overrides)
        return self.save('activities',row,row.get('returned') or self.old)

    def go(self, route):
        self.page.evaluate("route=>location.hash=route", route)

    def test_copy_is_previewed_checks_future_versions_and_never_copies_notes(self):
        source=self.person_row('S10')
        clean=self.person_row('C10',rotation_start=self.day(2),rotation_end=self.day(16))
        conflict=self.person_row('B10')
        self.stage(source,0,6,notes='合成个人调期原因')
        self.stage(source,9,17,department=self.b,notes='原个人备注')
        self.stage(source,20,30,status='取消')
        self.save('rotations',dict(person=conflict,department=self.b,start=self.day(7),
                                  end=self.day(10),status='有效'),self.day(4))
        self.page.reload()
        self.go('rotations')
        self.page.locator('[data-action="copy-rotations"]').click()
        self.page.locator('#copy-source').select_option(source)
        for target in (clean,conflict):
            self.page.locator(f'[name=copy-target][value="{target}"]').check()
        self.page.locator('#copy-days').fill('2')
        save=self.page.locator('#copy-save')
        expect(save).to_be_disabled(timeout=1200)
        before=self.store.view(self.now)['revision']
        preview=self.page.locator('#copy-preview')
        preview.click()
        rows=self.page.locator('#copy-results [data-copy-person]')
        expect(rows).to_have_count(2)
        expect(rows.filter(has_text='B10')).to_contain_text('重叠')
        clean_row=rows.filter(has_text='C10')
        for label in (self.day(2),self.day(19),'空档','超出'):
            expect(clean_row).to_contain_text(label)
        expect(save).to_be_disabled()
        self.assertEqual(self.store.view(self.now)['revision'],before)
        self.page.locator(f'[name=copy-target][value="{conflict}"]').uncheck()
        preview.click()
        expect(save).to_be_enabled()
        self.page.locator('#copy-days').fill('3')
        expect(save).to_be_disabled()
        preview.click()
        expect(save).to_be_enabled()
        save.click()
        expect(self.page.locator('#utility')).not_to_be_visible()
        rows=[r for r in self.store.view(self.day(5))['data']['rotations'] if r['person']==clean]
        self.assertCountEqual([r['start'] for r in rows],[self.day(3),self.day(12)])
        self.assertTrue(all(not r['notes'] for r in rows))
        self.assertEqual(len([r for r in self.store.view(self.day(5))['data']['rotations']
                              if r['person']==conflict]),1)

    def test_month_coalesces_contiguous_same_department_and_shows_next_placement(self):
        person=self.person_row('月度06')
        self.stage(person,-65,-40)
        self.stage(person,-39,0)
        self.stage(person,1,45,department=self.b)
        self.page.reload()
        self.go('rotations')
        self.page.locator('[data-action=rotation-month]').click()
        a=self.page.locator(f'#month-list [data-month-department="{self.a}"]')
        expect(a).to_contain_text('上月延续',timeout=1200)
        expect(a.locator('[data-month-person]')).to_have_count(1)
        expect(a).to_contain_text('转出')
        expect(a).to_contain_text('外科')
        expect(a).to_contain_text(self.day(1))

    def test_stale_copy_does_not_partially_apply_and_requires_new_preview(self):
        person=self.person_row('R20')
        other=self.person_row('R21')
        self.stage(person,0,5)
        self.page.reload()
        self.go('rotations')
        self.page.locator('[data-action=copy-rotations]').click()
        self.page.locator('#copy-source').select_option(person)
        self.page.locator(f'[name=copy-target][value="{other}"]').check()
        self.page.locator('#copy-preview').click(timeout=1400)
        save=self.page.locator('#copy-save')
        expect(save).to_be_enabled()
        self.stage(other,2,4)
        save.click()
        expect(self.page.locator('#copy-status')).to_contain_text('已变化')
        expect(save).to_be_disabled()
        self.assertEqual(len(self.store.view(self.now)['data']['rotations']),2)

    def test_personnel_pages_keep_old_routes_and_fit_all_controls_at_1024(self):
        person=self.person_row('0007',title='康复医学科副主任医师（聘）',position='副主任',department=self.a)
        self.away(person,-2,14,destination='合成外地医院康复专科联合支援工作',support_task='支援项目')
        self.page.set_viewport_size(dict(width=1024,height=900))
        self.page.reload()
        for route in ('data/people','people','data/activities','rotations','people/flow'):
            self.go(route)
            expect(self.page.locator('#page-title')).to_have_text('人员管理',timeout=1500)
            expect(self.page.locator('.personnel-tabs button')).to_have_text(
                ['全部人员','轮转与定科','人员安排','人员流向'])
            if route in ('rotations','people/flow'):
                continue
            row=self.page.locator('#list-table tbody tr').filter(has_text='合成人员0007')
            for token in ('内科','合成人员0007','详情','编辑'):
                expect(row).to_contain_text(token)
            if route.endswith('people'):
                expect(row).to_contain_text('康复医学科副主任医师（聘）')
                expect(row).to_contain_text('副主任')
            for width in (1024,1280,1440,1920):
                self.page.set_viewport_size(dict(width=width,height=920))
                if route.endswith('people'):
                    self.assertTrue(self.page.locator('[data-personnel-table] th[data-column=status]').evaluate(
                        """cell=>{const label=cell.querySelector('button')||cell;
                        const text=document.createRange();text.selectNodeContents(label);
                        return text.getClientRects().length===1}"""))
                if route=='data/activities':
                    self.assertTrue(row.locator('td[data-column=start],td[data-column=end]').evaluate_all(
                        """cells=>cells.every(cell=>{
                            const range=document.createRange();range.selectNodeContents(cell);
                            return range.getClientRects().length===1 && cell.scrollWidth<=cell.clientWidth+1;
                        })"""),width)
                self.assertTrue(row.evaluate("""r=>{
                    const wrap=r.closest('.table-wrap');
                    return wrap.scrollWidth<=wrap.clientWidth+1 && [...r.querySelectorAll('button')].every(b=>
                       b.getBoundingClientRect().right<=innerWidth && b.scrollWidth<=b.clientWidth+1)
                }"""),(width,route))
        self.page.locator('[data-personnel-tab=activities]').click()
        expect(self.page.locator('#activity-kind')).to_be_visible()
        self.page.locator('#search').fill('支援项目')
        expect(self.page.locator('#row-count')).to_contain_text('1 条')
        self.page.locator('#list-table [data-detail=people]').first.click()
        expect(self.page.locator('#person-current')).to_contain_text('正式所属')
        expect(self.page.locator('#person-current')).to_contain_text('脱岗')
        expect(self.page.locator('#person-journey')).to_contain_text('支援项目')

    def test_department_context_survives_personnel_tabs_date_change_and_return(self):
        first=self.person_row('F01',department=self.a)
        other=self.person_row('F02',department=self.b)
        for person in (first,other):
            self.away(person,-2,20)
        self.page.reload()
        self.go('departments')
        loc=self.page.locator
        loc('#department-search').fill('内')
        loc(f'[data-workspace-department="{self.a}"]').click()
        loc('.workspace-tabs [data-workspace-tab=people]').click()
        origin=loc(f'[data-workspace-related=people][data-id="{first}"]')
        origin.click()
        expect(loc('#editor')).to_be_visible()
        self.page.keyboard.press('Escape')
        loc('[data-personnel-tab=activities]').click()
        expect(loc('#list-table tbody tr')).to_have_count(1)
        loc('[data-personnel-tab=flow]').click()
        expect(loc('#flow-department')).to_be_visible(timeout=1200)
        expect(loc('#flow-department')).to_have_value(self.a)
        expect(loc('#flow-table')).to_contain_text('合成人员F01')
        expect(loc('#flow-table')).not_to_contain_text('合成人员F02')
        self.asof(self.day(-1))
        loc('[data-return-department]').click()
        expect(loc('#asof')).to_have_value(self.now)
        expect(loc('#department-search')).to_have_value('内')
        expect(origin).to_be_focused()

    def test_flow_views_distinguish_current_next_past_and_gaps_between_support_assignments(self):
        peer=self.person_row('0008',department=self.a)
        rotating=self.person_row('0009')
        self.stage(rotating,-12,3)
        self.stage(rotating,4,25,department=self.b)
        self.away(self.person,-85,-66,returned=self.day(-64),support_task='连续性测试',destination='新疆甲院')
        self.away(peer,8,15,support_task='连续性测试',destination='新疆乙院')
        self.away(self.person,-10,7,kind='培训',destination='院内学习',host_department=self.a,off_duty='不脱岗')
        self.page.reload()
        self.go('people/flow')
        table=self.page.locator('#flow-table')
        expect(table).to_be_visible(timeout=1400)
        current=table.locator('tbody tr').filter(has_text='0009')
        expect(current).to_have_count(1)
        for value in ('内科',self.day(3),'外科',self.day(4)):
            expect(current).to_contain_text(value)
        self.page.locator('[data-flow-mode=department]').click()
        self.page.locator('#flow-department').select_option(self.a)
        expect(table).to_contain_text('院内跨科')
        expect(table).to_contain_text('测试医生')
        expect(table).to_contain_text('0009')
        self.page.locator('[data-flow-mode=destination]').click()
        self.page.locator('#flow-search').fill('连续性测试')
        expect(table.locator('tbody tr')).to_have_count(0)
        self.page.locator('#flow-range').select_option('all')
        expect(table.locator('tbody tr')).to_have_count(2)
        expect(table).to_contain_text('已返回')
        expect(table).to_contain_text('待开始')
        for value in ('缺人','接替提醒'):
            expect(table).not_to_contain_text(value)
        self.page.locator('#flow-range').select_option('current')
        self.asof(self.day(16))
        expect(table.locator('tbody tr')).to_have_count(1)
        expect(table).to_contain_text('到期未确认')
        expect(table).to_contain_text('新疆乙院')
        expect(table.locator('[data-return]')).to_be_visible()
        self.assertEqual(len(self.store.view(self.day(180))['data']['activities']),3)

    def test_cross_department_form_preserves_settlement_and_records_host_separately(self):
        self.go('data/activities')
        self.page.locator('[data-new=activities]').first.click()
        form=self.page.locator('#editor')
        form.locator('[name=person]').select_option(self.person)
        form.locator('[name=kind]').select_option('培训')
        expect(form.locator('[name=host_department]')).to_be_visible(timeout=1000)
        form.locator('[name=host_department]').select_option(self.a)
        form.locator('[name=destination]').fill('联合学习')
        form.locator('[name=start]').fill(self.now)
        form.locator('[name=end]').fill(self.day(6))
        form.locator('[name=off_duty]').select_option('不脱岗')
        form.locator('[name=status]').select_option('有效')
        form.locator('[type=submit]').click()
        self.page.locator('#edit-confirm-save').click()
        expect(form).not_to_be_visible()
        view=self.store.view(self.now)
        person=view['data']['people'][0]
        self.assertEqual((person['department'],person['current_department'],person['completed_date']),
                         (self.b,self.b,self.old))
        self.assertFalse(person['off_duty'])
        self.assertEqual(view['data']['activities'][0]['host_department'],self.a)
        expect(self.page.locator('#list-table')).to_contain_text('内科')
        expect(self.page.locator('#list-table')).to_contain_text('外科')

    def test_seven_day_alerts_are_distinct_once_daily_and_preserve_30_day_scope(self):
        expect(self.page.locator('#plan-alert')).to_have_count(0)
        combined=self.person_row('0002')
        later=self.person_row('0003')
        past=self.person_row('0004')
        actual=self.person_row('0005')
        self.away(combined,-10,7)
        self.stage(combined,-8,0)
        self.away(later,-5,8)
        self.stage(later,-7,8)
        self.away(past,-6,-1)
        self.away(past,-7,-2,kind='培训')
        self.away(actual,-4,5,returned=self.now)
        self.away(self.person,-4,2,off_duty='不脱岗')
        self.page.reload()
        expect(self.page.locator('.cockpit-plans')).to_be_visible()
        plans=self.page.evaluate('state.medical_metrics.plans')
        self.assertEqual(set(plans['returning']['ids']),{combined,later})
        self.assertEqual(set(plans['rotation_ending']['ids']),{combined,later})
        self.assertEqual(set(plans['reminders']['ids']),{combined,past})
        alert=self.page.locator('#plan-alert')
        expect(alert).to_contain_text('2 人')
        alert.get_by_role('button',name='查看名单').click()
        rows=self.page.locator('#plan-alert-list tbody tr')
        expect(rows).to_have_count(2)
        both=rows.filter(has_text='0002')
        expect(self.page.locator('#plan-alert-list th')).to_have_text(['人员','预计返回','轮转阶段结束','到期未确认'])
        expect(both.locator('td').nth(1)).to_have_text(self.day(7))
        expect(both.locator('td').nth(2)).to_have_text(self.now)
        past_cell=rows.filter(has_text='0004').locator('td').nth(3)
        for offset in (-1,-2):
            expect(past_cell).to_contain_text(self.day(offset))
        expect(rows.filter(has_text='0003')).to_have_count(0)
        self.page.keyboard.press('Escape')
        self.page.reload()
        expect(self.page.locator('.cockpit-plans')).to_be_visible()
        expect(alert).to_have_count(0)
        expect(self.page.locator('[data-plan-list]')).to_be_visible()
        self.assertEqual(self.page.evaluate("localStorage.getItem('plan-notice-day')"),self.now)
        self.asof(self.day(-3))
        expect(self.page.locator('[data-plan-list]')).to_have_count(0)
        expect(alert).to_have_count(0)

    def test_overlap_uses_last_return_and_never_auto_returns(self):
        self.away(self.person,-10,7)
        self.away(self.person,-10,8,kind='进修')
        def reminders(day):
            return self.store.view(self.day(day))['medical_metrics']['plans']['reminders']
        self.assertEqual(reminders(0)['count'],0)
        self.assertEqual(reminders(1)['ids'],[self.person])
        self.assertEqual(reminders(9)['ids'],[self.person])
        self.assertEqual(self.store.view(self.day(9))['stats']['overdue'],1)
