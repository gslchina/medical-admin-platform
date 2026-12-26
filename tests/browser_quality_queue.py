"""Task-month accounting and the cross-month queue, with synthetic workbench data only."""
import unittest

from playwright.sync_api import expect

import browser_quality as original
from medical_admin.quality import Quality
from test_quality import publish_body
from test_quality_cases import answers, checked_file


LONG_DEPT = '合成心血管与呼吸系统疾病多学科联合诊疗中心一病区危重症联合检查专科'


def publish(service, month, due, rows, *, kind='blood', person=None):
    body = dict(month=month, due=due, mode='monthly' if person else 'direct', kind=kind,
                source='合成清单', method='mixed', inspectors=[person] if person else [],
                rate='100', rows=rows)
    plan = service.change(dict(body, action='preview'))
    return service.change(publish_body(body, plan))['task']


def seed_queue(store, person, department='内科'):
    service = Quality(store)
    for num, (state, date) in enumerate((
            ('replied', '11-30'), ('accepted', '12-21'), ('submitted', '12-24'),
            ('accepted', '12-25'), ('submitted', '12-26'), ('replied', '12-26'),
            ('assigned', '11-27'), ('rectify', '12-10')), 1):
        deadline = '2026-' + date
        month = deadline[:7]
        kind = 'running' if num in (2, 4) else 'blood'
        task = publish(service, month, month + '-28' if state in ('replied', 'rectify') else deadline,
                       [dict(ref=f'QC-{num:02}', dept=department, event='事件01')], kind=kind,
                       person=person if state == 'assigned' else None)
        if state in ('accepted', 'assigned'):
            continue
        item = next(r for r in service.change(dict(action='list', month=month))['rows'] if r['task'] == task)
        version = dict(id=item['id'], revision=item['revision'])
        version, = service.change(dict(action='submit_case', **version, answers=answers(kind),
                                       items=[version]))['items']
        if state in ('replied', 'rectify'):
            version = service.change(dict(action='rectify', **version, note='合成要求', deadline=deadline))
            if state == 'replied':
                service.change(dict(action='reply', id=version['id'], revision=version['revision'],
                                    cause='合成原因', measures='合成措施', proof='索引甲'))


class QualityQueue(unittest.TestCase):
    setUpClass = classmethod(original.QualityBrowser.setUpClass.__func__)
    tearDownClass = classmethod(original.QualityBrowser.tearDownClass.__func__)
    tearDown = original.QualityBrowser.tearDown
    save = original.QualityBrowser.save
    click = original.QualityBrowser.click

    def setUp(self):
        original.QualityBrowser.setUp(self)
        self.service = Quality(self.store)

    def refresh(self):
        self.page.reload()
        self.page.locator('.mq-metric').first.wait_for()

    def ids(self, selector):
        return self.page.locator(selector).evaluate_all(
            "nodes => nodes.map(n => Number(n.dataset.mqOrigin.split('-').at(-1)))")

    def test_earliest_cross_month_record_stays_first_in_all(self):
        seed_queue(self.store, self.person)
        self.refresh()
        self.assertEqual(self.ids('.mq-todo'), [1, 2, 3, 4, 5])
        self.click('全部 6')
        self.assertEqual(self.ids('[data-mq-origin^="ref-"]'), [1, 2, 3, 4, 5, 6])

    def origin(self, num, slot='todo'):
        return self.page.locator(f'[data-mq-origin="{slot}-{num}"]')

    def assert_focus(self, target):
        expect(target).to_be_focused()
        self.assertTrue(target.evaluate("""e => {
            const b=e.getBoundingClientRect(), bar=document.querySelector('.topbar').getBoundingClientRect();
            return b.top>=bar.bottom && b.bottom<=innerHeight && b.left>=0 && b.right<=innerWidth &&
                e.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2));
        }"""), target.inner_text())

    def metric_counts(self):
        return [int(v) for v in self.page.locator('.mq-metric strong').all_text_contents()]

    def test_default_inbox_full_scope_and_month_switch(self):
        seed_queue(self.store, self.person)
        p = self.page
        p.locator('#nav a[href="#dashboard"]').click()
        expect(p.locator('#quality-home')).to_contain_text('待办 6')
        p.locator('#quality-home').press('Enter')
        inbox = p.get_by_role('button', name='医务科待办', exact=True)
        expect(inbox).to_have_attribute('aria-pressed', 'true')
        expect(inbox).to_have_text('医务科待办 6')
        self.assertEqual(self.ids('.mq-entry'), [1, 2, 3, 4, 5, 6])
        self.assertEqual(self.metric_counts(), [2, 0, 2, 1, 1, 0])
        expect(self.origin(1)).to_contain_text('2026-11-30')
        expect(self.origin(6)).to_contain_text('2026-12-26')
        self.click('只看前五')
        self.assertEqual(self.ids('.mq-entry'), [1, 2, 3, 4, 5])
        self.click('显示全部')
        self.origin(6).press('Enter')
        expect(p.get_by_role('button', name='复核通过并销号')).to_be_visible()
        self.click('‹ 返回')
        self.assert_focus(self.origin(6))
        self.click('月度管理')
        expect(p.get_by_role('heading', name='月度检查')).to_be_visible()
        expect(p.get_by_role('button', name='导出月报')).to_be_visible()
        expect(p.get_by_role('button', name='追加专项')).to_be_visible()
        self.assertEqual(self.ids('.mq-todo'), [1, 2, 3, 4, 5])
        p.get_by_label('检查月份', exact=True).fill('2026-11')
        expect(p.locator('.mq-metric', has_text='待回收')).to_contain_text('1')
        self.assertEqual(self.metric_counts(), [0, 1, 0, 0, 1, 0])
        self.click('医务科待办')
        self.assertEqual(self.ids('.mq-entry'), [1, 2, 3, 4, 5, 6])
        self.click('待回收 1')
        self.assertEqual(self.ids('[data-mq-origin^="ref-"]'), [7])
        expect(p.get_by_role('button', name='派发表', exact=True)).to_be_visible()
        self.click('‹ 返回检查安排')
        self.click('待科室回报 1')
        self.assertEqual(self.ids('[data-mq-origin^="ref-"]'), [8])
        expect(p.get_by_role('button', name='登记回报', exact=True)).to_be_visible()
        self.click('‹ 返回检查安排')
        self.click('其他月份未结 · 6 条')
        self.assertEqual(self.ids('[data-mq-origin^="ref-"]'), [8, 2, 3, 4, 5, 6])

    def test_filtered_scope_keeps_order_location_and_empty_state(self):
        seed_queue(self.store, self.person)
        self.refresh()
        p = self.page
        query = p.get_by_label('筛选明细', exact=True)
        queue = p.get_by_label('办理进度', exact=True)
        task = p.get_by_label('所属任务', exact=True)
        kind = p.get_by_label('检查项目', exact=True)
        kind.select_option('blood')
        query.fill('qc-0')
        self.assertEqual(self.ids('.mq-entry'), [1, 3, 5, 6])
        self.click('全部 4')
        self.assertEqual(self.ids('[data-mq-origin^="ref-"]'), [1, 3, 5, 6])
        self.origin(5, 'action').press('Enter')
        self.click('‹ 返回')
        expect(query).to_have_value('qc-0')
        expect(kind).to_have_value('blood')
        self.assert_focus(self.origin(5, 'action'))
        self.click('‹ 返回检查安排')
        expect(query).to_have_value('qc-0')
        expect(kind).to_have_value('blood')
        queue.select_option('verifications')
        self.assertEqual(self.ids('.mq-entry'), [1, 6])
        task.select_option('1')
        self.assertEqual(self.ids('.mq-entry'), [1])
        self.origin(1).press('Enter')
        p.get_by_label('复核意见', exact=True).fill('合成复核')
        self.click('复核通过并销号')
        expect(p.get_by_text('没有符合条件的待办，请调整筛选或重置。')).to_be_visible()
        self.assert_focus(query)
        expect(task).to_have_value('1')
        expect(queue).to_have_value('verifications')
        expect(kind).to_have_value('blood')
        expect(query).to_have_value('qc-0')
        self.assertEqual(self.service.change(dict(action='detail', id=1))['state'], 'verified')
        self.click('重置')
        expect(task).to_have_value('')
        expect(queue).to_have_value('todo')
        expect(query).to_have_value('')
        self.assertEqual(self.ids('.mq-entry'), [2, 3, 4, 5, 6])

    def test_review_advances_to_next_and_last_returns_to_search(self):
        seed_queue(self.store, self.person)
        self.refresh()
        p = self.page
        p.get_by_label('办理进度', exact=True).select_option('reviews')
        self.click('全部 2')
        for num in (3, 5):
            self.origin(num, 'action').press('Enter')
            self.click('审结，无需整改')
            expect(p.get_by_label('办理进度')).to_have_value('reviews')
            if num == 3:
                self.assert_focus(self.origin(5, 'action'))
                self.assertEqual(self.ids('[data-mq-origin^="ref-"]'), [5])
            else:
                self.assert_focus(p.get_by_label('筛选明细'))
        self.click('‹ 返回检查安排')
        expect(p.get_by_label('办理进度')).to_have_value('reviews')
        self.assertEqual(self.metric_counts(), [2, 0, 0, 1, 1, 2])

    def test_same_task_same_day_events_submit_and_return_to_original(self):
        rows = [dict(ref='0007', dept='内科', event=f'事件{i}') for i in (2, 1)]
        publish(self.service, '2026-11', '2026-12-24', rows)
        publish(self.service, '2026-12', '2026-12-24', [dict(ref='0008', dept='外科')])
        self.refresh()
        self.assertEqual(self.ids('.mq-entry'), [1, 2, 3])
        p = self.page
        query = p.get_by_label('筛选明细')
        query.fill('事件1')
        self.assertEqual(self.ids('.mq-entry'), [2])
        self.origin(2).press('Enter')
        for label in ('暂存，检查下一次', '提交本份送审'):
            expect(p.get_by_role('button', name=label, exact=True)).to_be_visible()
            original.QualityBrowser.mark(self)
            self.click(label)
        self.click('返回检查安排')
        self.assert_focus(self.origin(2))
        expect(query).to_have_value('事件1')
        expect(self.origin(2)).to_contain_text('待审阅')
        self.click('重置')
        self.assertEqual(self.ids('.mq-entry'), [1, 2, 3])
        self.assertEqual(self.metric_counts(), [1, 0, 0, 0, 0, 0])
        self.click('全部 3')
        self.assertEqual(self.ids('[data-mq-origin^="ref-"]'), [1, 2, 3])

    def test_paging_and_long_department_with_keyboard(self):
        dept = LONG_DEPT
        self.save('departments', dict(name=dept, category='临床', status='启用'), self.old)
        rows = [dict(ref=f'QC-{i:04}', dept=dept, event='事件01') for i in range(1, 42)]
        publish(self.service, '2026-11', '2026-12-21', rows)
        self.refresh()
        p = self.page
        p.set_viewport_size(dict(width=512, height=384))
        self.assertEqual(self.ids('.mq-entry'), list(range(1, 41)))
        self.click('下一页')
        self.assertEqual(self.ids('.mq-entry'), [41])
        self.assert_focus(self.origin(41))
        self.origin(41).press('Enter')
        self.click('‹ 返回')
        self.assert_focus(self.origin(41))
        self.click('上一页')
        self.assert_focus(self.origin(1))
        for width, height in ((1024, 768), (720, 450), (512, 384), (390, 790)):
            p.set_viewport_size(dict(width=width, height=height))
            self.assertTrue(p.evaluate('document.documentElement.scrollWidth<=innerWidth'))
            self.origin(1).focus()
            for num, key in zip((2, 3, 4, 3, 2, 1), ['Tab'] * 3 + ['Shift+Tab'] * 3):
                p.keyboard.press(key)
                self.assert_focus(self.origin(num))
        p.get_by_label('筛选明细').fill('QC-0041')
        expect(self.origin(41)).to_contain_text(dept)
        self.assertEqual(self.ids('.mq-entry'), [41])
        self.click('全部 1')
        for width, height in ((512, 384), (640, 360), (720, 450), (960, 540), (1024, 768), (390, 790)):
            with self.subTest(width=width):
                p.set_viewport_size(dict(width=width, height=height))
                self.origin(41, 'ref').press('Tab')
                action = self.origin(41, 'action')
                self.assert_focus(action)
                self.assertTrue(action.evaluate("""e=>{
                    const row=e.closest('tr'), ref=row.querySelector('button'), due=row.cells[5];
                    const lines=node=>{
                        const r=document.createRange();
                        r.selectNodeContents(node);
                        return r.getClientRects().length;
                    };
                    const b=ref.getBoundingClientRect(), header=document.querySelector('.topbar').getBoundingClientRect();
                    return lines(due)===1 && lines(e)===1 && b.top>=header.bottom && b.bottom<=innerHeight &&
                           ref.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2)) &&
                           document.documentElement.scrollWidth<=innerWidth;
                }"""))

    def test_load_failure_never_reports_zero_or_loses_origin(self):
        seed_queue(self.store, self.person)
        p = self.page
        def unavailable(route):
            route.fulfill(status=503, json={'error': '合成读取失败'})
        p.route('**/api/quality', unavailable, times=1)
        p.reload()
        retry = p.get_by_role('button', name='重新加载', exact=True)
        expect(retry).to_be_visible()
        expect(p.locator('.mq-metric')).to_have_count(0)
        expect(p.get_by_text('暂无待办。', exact=False)).to_have_count(0)
        retry.press('Enter')
        query = p.get_by_label('筛选明细')
        query.fill('QC-06')
        p.route('**/api/quality', unavailable, times=1)
        self.origin(6).press('Enter')
        expect(p.locator('#toast')).to_have_text('合成读取失败')
        expect(query).to_have_value('QC-06')
        self.assert_focus(self.origin(6))
        self.origin(6).press('Enter')
        expect(p.get_by_role('button', name='复核通过并销号')).to_be_visible()

    def test_offline_and_direct_returns_go_to_different_queues(self):
        seed_queue(self.store, self.person)
        service = self.service
        encoded = checked_file(service.change(dict(action='export', ids=[7]))['file'])
        preview = service.change(dict(action='preview_excel', file=encoded))
        service.change(dict(action='import_excel', file=encoded, preview=preview['preview']))
        self.refresh()
        p = self.page
        worker = p.get_by_label('受派人员', exact=True)
        worker.select_option(self.person)
        self.assertEqual(self.ids('.mq-entry'), [7])
        self.origin(7).press('Enter')
        p.get_by_label('审阅意见或整改要求').fill('合成退回')
        self.click('退回补充')
        self.assert_focus(p.get_by_label('筛选明细'))
        expect(worker).to_have_value(self.person)
        self.click('待回收 1')
        expect(self.origin(7, 'action')).to_have_text('重新导出')
        self.click('‹ 返回检查安排')
        self.assert_focus(p.get_by_role('button', name='待回收 1', exact=True))
        self.click('重置')
        self.origin(3).press('Enter')
        p.get_by_label('审阅意见或整改要求').fill('合成退回')
        self.click('退回补充')
        self.assert_focus(self.origin(3))
        expect(self.origin(3)).to_contain_text('补充检查')
        p.get_by_label('办理进度').select_option('checks')
        self.assertEqual(self.ids('.mq-entry'), [2, 3, 4])
        self.assertEqual(self.metric_counts(), [3, 0, 1, 1, 1, 0])

    def test_verify_then_rectify_from_first_five_and_back_to_waiting(self):
        self.save('departments', dict(name=LONG_DEPT, category='临床', status='启用'), self.old)
        seed_queue(self.store, self.person, LONG_DEPT)
        self.refresh()
        p = self.page
        p.set_viewport_size(dict(width=960, height=540))
        self.click('只看前五')
        self.origin(1).press('Enter')
        p.get_by_label('复核意见', exact=True).fill('已核对合成材料')
        self.click('复核通过并销号')
        self.assert_focus(self.origin(2))
        expect(p.locator('#toast')).to_have_text('核验销号已保存')
        self.assertTrue(self.origin(2).evaluate("""e=>{
            const b=e.getBoundingClientRect(), notice=document.querySelector('#toast').getBoundingClientRect();
            return b.bottom<=notice.top || b.top>=notice.bottom || b.right<=notice.left || b.left>=notice.right;
        }"""))
        expect(p.get_by_role('button', name='显示全部', exact=True)).to_have_attribute('aria-pressed', 'true')
        self.origin(3).press('Enter')
        p.get_by_label('审阅意见或整改要求').fill('合成要求')
        p.get_by_label('整改期限').fill('2026-12-18')
        self.click('登记下发整改')
        expect(p.get_by_label('原因分析')).to_be_visible()
        self.click('‹ 返回')
        self.assert_focus(self.origin(4))
        self.assertEqual(self.ids('.mq-entry'), [2, 4, 5, 6])
        self.click('待科室回报 2')
        self.assertEqual(self.ids('[data-mq-origin^="ref-"]'), [8, 3])
        self.origin(3, 'action').press('Enter')
        for label in ('原因分析', '整改措施', '落实及佐证位置'):
            p.get_by_label(label, exact=True).fill('合成' + label)
        self.click('登记回报，进入复核')
        expect(p.get_by_label('复核意见', exact=True)).to_be_visible()
        self.click('‹ 返回')
        self.assert_focus(self.origin(8, 'action'))
        self.click('‹ 返回检查安排')
        self.assert_focus(p.get_by_role('button', name='待科室回报 1', exact=True))
        self.assertEqual(self.ids('.mq-entry'), [3, 2, 4, 5, 6])
        expect(self.origin(3)).to_contain_text('待复核')
        self.assertEqual(self.metric_counts(), [2, 0, 1, 1, 2, 0])

    def test_last_page_closes_to_nearest_action_and_retains_task_month(self):
        rows = [dict(ref=f'QC-{i:04}', dept='内科') for i in range(1, 42)]
        publish(self.service, '2026-11', '2026-12-21', rows)
        last = dict(id=41, revision=1)
        self.service.change(dict(action='submit_case', **last, answers=answers(), items=[last]))
        self.refresh()
        self.click('下一页')
        self.click('全部 41')
        self.assertEqual(self.ids('[data-mq-origin^="ref-"]'), [41])
        self.origin(41, 'action').press('Enter')
        self.click('审结，无需整改')
        self.assert_focus(self.origin(40, 'action'))
        self.click('‹ 返回检查安排')
        self.assert_focus(self.page.get_by_role('button', name='全部 40', exact=True))
        expect(self.page.get_by_label('检查月份')).to_have_value('2026-12')
        self.assertEqual(self.ids('.mq-entry'), list(range(1, 41)))

    def test_concurrent_review_rejects_stale_decision(self):
        seed_queue(self.store, self.person)
        self.refresh()
        p = self.page
        self.origin(3).press('Enter')
        p.get_by_label('审阅意见或整改要求').fill('未送出的合成意见')
        row = self.service.change(dict(action='detail', id=3))
        self.service.change(dict(action='return', id=3, revision=row['revision'], note='合成补充'))
        self.click('审结，无需整改')
        expect(p.locator('#toast')).to_contain_text('已更新')
        expect(p.get_by_label('审阅意见或整改要求')).to_have_value('未送出的合成意见')
        self.assertEqual(self.service.change(dict(action='detail', id=3))['state'], 'returned')

    def test_mouse_press_keeps_review_target_until_click(self):
        p = self.page
        p.set_viewport_size(dict(width=512, height=384))
        self.click('直接抽检')
        p.get_by_label('检查表', exact=True).select_option('blood')
        p.get_by_label('名单来源', exact=True).fill('合成清单')
        p.get_by_label('病历代号、科室', exact=False).fill('QC-01，内科，01，归档')
        self.click('预览抽检')
        self.click('开始逐份检查')
        expect(p.locator('.qcf-status')).to_have_count(9)
        original.QualityBrowser.mark(self)
        p.locator('.qcf-status').first.select_option('fail')
        p.locator('.qcf-note').first.fill('合成缺陷')
        self.click('提交本份送审')
        self.click('审阅本批')
        target = self.origin(1, 'action')
        expect(target).to_have_text('审阅')
        # The button fits but the rest of the row is still below the fold.
        target.evaluate('e=>window.scrollBy(0,e.getBoundingClientRect().bottom-innerHeight+12)')
        box = target.bounding_box()
        p.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
        before = p.evaluate('scrollY')
        p.mouse.down()
        pressed = p.evaluate('scrollY')
        p.mouse.up()
        self.assertEqual(before, pressed)
        expect(p.get_by_label('审阅意见或整改要求', exact=True)).to_be_visible()
        self.click('‹ 返回')
        self.assert_focus(target)
