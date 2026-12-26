"""Synthetic cases through the actual single-user workbench and its checklists."""
from io import BytesIO
import os
from pathlib import Path
import unittest

from openpyxl import load_workbook
from playwright.sync_api import expect

import browser_workbench_navigation as navigation
import browser_workflow as bw


class QualityBrowser(unittest.TestCase):
    setUpClass = classmethod(bw.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(bw.WorkflowBrowser.tearDownClass.__func__)
    tearDown = bw.WorkflowBrowser.tearDown
    save = bw.WorkflowBrowser.save

    def setUp(self):
        bw.WorkflowBrowser.setUp(self)
        current = self.store.current(self.now)['people'][self.person]
        self.save('people', dict(current, qc_role='科室质控员'), self.now, self.person)
        self.page.clock.set_fixed_time("2026-12-24T04:00:00Z")
        self.accept_dialog = True
        self.page.on('dialog', lambda d: d.accept() if self.accept_dialog else d.dismiss())
        self.page.on('console', lambda m: self.errors.append(m.text) if 'Content Security Policy' in m.text else None)
        self.page.reload()
        self.page.locator('#quality-home').wait_for()
        self.page.locator('#nav a[href="#quality"]').click()
        self.page.locator('.mq-metric').first.wait_for()

    def shot(self, key):
        out = os.environ.get('QUALITY_SHOTS')
        if out:
            self.page.screenshot(path=str(Path(out) / (key + '.png')))

    def click(self, label):
        self.page.get_by_role('button', name=label, exact=True).first.click()

    def fill(self, label, content):
        self.page.get_by_label(label, exact=True).fill(content)

    def start(self, kind, lines, direct=True):
        self.click('直接抽检' if direct else '派发检查')
        self.page.get_by_label('检查表', exact=True).select_option(kind)
        self.fill('名单来源', '合成清单')
        self.page.get_by_label('病历代号、科室', exact=False).fill(lines)
        if not direct:
            self.page.get_by_text('测试医生 · 0001', exact=True).click()
            if kind not in ('blood','surgery','implant'):
                self.fill('比例（%）','100')
        self.click('预览抽检' if direct else '预览分派')
        self.page.get_by_role('button',name='开始逐份检查' if direct else '确认派发',exact=True).wait_for()
        self.shot(('direct-' if direct else 'preview-')+kind)
        self.click('开始逐份检查' if direct else '确认派发')

    def mark(self):
        self.page.locator('.qcf-status').evaluate_all("""nodes => nodes.forEach(s => {
          s.value='pass';
          s.dispatchEvent(new Event('change',{bubbles:true}));
          s.dispatchEvent(new Event('input',{bubbles:true}));
        })""")

    def test_primary_navigation_and_dashboard(self):
        links = navigation.LINKS
        p=self.page
        expect(p.locator('#nav a')).to_have_text([name for name,_ in links])
        self.assertEqual(p.locator('#nav a').evaluate_all('ls=>ls.map(l=>l.hash)'),['#'+key for _,key in links])
        expect(p.locator('#nav .nav-title')).to_have_text(['人员与培养','医政管理','医疗质量与安全','科室与资源'])
        expect(p.get_by_role('group',name='医疗质量与安全').locator('a')).to_have_text('病历质控')
        expect(p.locator('#nav a[aria-current]')).to_have_text('病历质控')
        expect(p.locator('.top-actions')).to_be_hidden()
        expect(p.locator('.mq-metric')).to_have_count(6)
        p.locator('#nav a[href="#office"]').click()
        expect(p.locator('#office-calendar')).to_be_visible()
        expect(p.locator('#content')).not_to_contain_text('病历质控')
        p.locator('#nav a[href="#dashboard"]').click()
        p.locator('#quality-home').click()
        expect(p.locator('.mq-metric')).to_have_count(6)
        self.start('running','R1，内科')
        expect(p.locator('.qcf-status')).to_have_count(107)
        expect(p.locator('.mq-run-rule .qcf-status')).to_have_count(80)
        expect(p.locator('.mq-run-time .qcf-status')).to_have_count(27)
        p.locator('.qcf-status').first.select_option('pass')
        self.click('暂存本份')
        expect(p.locator('#toast')).to_have_text('本次检查已暂存')
        p.locator('#nav a[href="#dashboard"]').click()
        expect(p.locator('#quality-home')).to_contain_text('待办 1')
        p.locator('#quality-home').click()
        self.click('全部 1')
        self.click('继续检查')
        expect(p.locator('.qcf-status').first).to_have_value('pass')

    def test_all_links_and_narrow_layout(self):
        p=self.page
        for width in (1920,1440,1280,1024,960,720,640,512,390):
            p.set_viewport_size(dict(width=width,height=790))
            self.assertTrue(p.evaluate('document.documentElement.scrollWidth<=innerWidth'),width)
            for label in ('派发检查','直接抽检'):
                expect(p.get_by_role('button',name=label,exact=True)).to_be_in_viewport()
        for width in (1366,390):
            p.set_viewport_size(dict(width=width,height=768))
            for route in ('office','data/people','people/training','consultations','technology',
                          'quality','departments','beds/workspace','contacts','data','dashboard'):
                link=p.locator('#nav a[href="#'+route+'"]')
                if not link.is_visible():
                    p.locator('[data-cockpit-menu]').click()
                link.click()
                expect(p.locator('#nav a[aria-current="page"]')).to_have_attribute('href','#'+route)
                if route=='quality':
                    expect(p.locator('.mq-metric')).to_have_count(6)
            expect(p.locator('#quality-home')).to_be_visible()
            self.assertTrue(p.evaluate('document.documentElement.scrollWidth<=innerWidth'),width)

    def test_leave_guard_and_lock_preserve_only_saved_answers(self):
        p=self.page
        self.start('running','SYN-01，内科')
        p.locator('.qcf-status').first.select_option('fail')
        note=p.locator('.qcf-note').first
        note.fill('已暂存合成说明')
        self.click('暂存本份')
        expect(p.locator('#toast')).to_have_text('本次检查已暂存')
        note.fill('未保存合成说明')
        self.accept_dialog=False
        with p.expect_event('dialog'):
            p.locator('#nav a[href="#dashboard"]').click()
        expect(p).to_have_url(self.url+'/#quality')
        expect(note).to_have_value('未保存合成说明')
        with self.server.lock:
            self.server.auth.sessions.clear()
        p.evaluate("()=>fetchSession('status')")
        expect(p).to_have_url(self.url+'/locked')
        expect(p.locator('#quality-workspace')).to_have_count(0)
        expect(p.locator('body')).not_to_contain_text('未保存合成说明')
        self.assertFalse(p.evaluate("()=>[localStorage,sessionStorage].some(s=>JSON.stringify(s).includes('合成说明'))"))
        p.locator('#password').fill('workflow-test-password')
        p.locator('#login-submit').click()
        p.locator('#quality-home').click()
        p.locator('.mq-todo').first.click()
        expect(note).to_have_value('已暂存合成说明')

    def test_cross_month_check_and_extra_project(self):
        p=self.page
        period=p.get_by_label('检查月份',exact=True)
        period.fill('2026-11')
        expect(p.get_by_label('检查月份',exact=True)).to_have_value('2026-11')
        self.start('running','NOV-01，内科')
        self.click('‹ 返回')
        self.click('‹ 返回检查安排')
        period.fill('2026-12')
        self.click('其他月份未结 · 1 条')
        self.fill('筛选明细','NOV')
        self.click('开始检查')
        expect(p.locator('#quality-workspace')).to_contain_text('2026-11')
        self.mark()
        self.click('提交本份送审')
        self.click('返回检查安排')
        expect(period).to_have_value('2026-12')
        expect(p.locator('.mq-metric',has_text='待审阅')).to_contain_text('0')
        self.click('全部 1')
        self.click('审阅')
        self.click('审结，无需整改')
        self.click('‹ 返回检查安排')
        self.click('追加专项')
        expect(p.get_by_label('任务类型',exact=True)).to_have_value('special')
        self.fill('名单来源','合成追加清单')
        p.get_by_label('病历代号、科室',exact=False).fill('EX-01，外科')
        p.get_by_text('测试医生 · 0001',exact=True).click()
        self.click('预览分派')
        self.click('确认派发')
        expect(p.locator('tbody .mq-assigned')).to_have_count(1)
        self.click('‹ 返回检查安排')
        expect(p.locator('#quality-workspace')).to_contain_text('已安排 0 / 7 项')
        expect(p.locator('#quality-workspace')).to_contain_text('临时专项')
        expect(p.locator('.mq-todo')).to_have_count(0)

    def test_direct_separate_cases_and_events(self):
        p=self.page
        self.start('blood','Q01，内科，第1次，归档\nQ01，内科，第2次，归档\nQ02，外科，第1次，运行')
        fields=p.locator('.qcf-status')
        expect(fields).to_have_count(9)
        self.mark()
        fields.first.select_option('fail')
        p.locator('.qcf-note').first.fill('合成记录待核对')
        self.click('暂存，检查下一次')
        expect(p.locator('button',has_text='第2次 · 当前')).to_be_disabled()
        expect(fields.first).to_have_value('')
        self.shot('blood-events')
        self.mark()
        self.click('暂存并换份')
        expect(p.locator('.mq-bar')).to_contain_text('Q02')
        expect(fields.first).to_have_value('')
        self.click('暂存并换份')
        expect(p.locator('.mq-bar')).to_contain_text('Q01')
        expect(fields.first).to_have_value('fail')
        expect(p.locator('.qcf-note').first).to_have_value('合成记录待核对')
        self.click('提交本份，进入下一份')
        expect(p.locator('.mq-bar')).to_contain_text('Q02')
        expect(fields.first).to_have_value('')
        self.mark()
        self.click('提交本份送审')
        self.click('审阅本批')
        expect(p.locator('tbody .mq-submitted')).to_have_count(3)
        self.click('审阅')
        self.fill('审阅意见或整改要求','补充依据')
        self.click('退回补充')
        self.click('重置')
        self.click('补充检查')
        expect(fields.first).to_have_value('fail')
        expect(p.locator('.qcf-note').first).to_have_value('合成记录待核对')
        expect(p.locator('#quality-workspace')).to_contain_text('补充依据')

    def test_vte_unknown_needs_reason_assessments_and_human_decision(self):
        p=self.page
        self.start('vte','V-01，内科，，运行，0001')
        expect(p.locator('#quality-workspace')).to_contain_text('主治医师工号 0001')
        risk=p.get_by_label('住院期间实际经历的风险阶段',exact=True)
        risk.select_option('both')
        p.get_by_label('基础预防措施实施',exact=True).select_option('pass')
        risk.select_option('unknown')
        checks=p.locator('.mq-vte .qcf-status:visible')
        expect(checks).to_have_count(4)
        self.click('提交本份送审')
        reason=p.get_by_label('住院期间实际经历的风险阶段说明',exact=True)
        expect(reason).to_be_focused()
        reason.fill('合成资料未能确认风险分组')
        p.get_by_label('接受初始 VTE 风险评估',exact=True).select_option('fail')
        self.fill('接受初始 VTE 风险评估说明','合成初评缺失')
        self.click('提交本份送审')
        expect(checks.nth(2)).to_be_focused()
        p.get_by_label('VTE 多时点动态评估',exact=True).select_option('pass')
        self.click('提交本份送审')
        expect(checks.last).to_be_focused()
        checks.last.select_option('no')
        self.fill('说明','合成手工判断')
        self.shot('unknown')
        self.click('暂存本份')
        expect(p.locator('#toast')).to_have_text('本次检查已暂存')
        self.click('‹ 返回')
        self.click('继续检查')
        expect(reason).to_have_value('合成资料未能确认风险分组')
        expect(checks.last).to_have_value('no')
        self.click('提交本份送审')
        self.click('审阅本批')
        self.click('审阅')
        expect(p.locator('.mq-vte .qcf-item:visible')).to_have_count(4)
        expect(p.locator('#quality-workspace')).to_contain_text('人工判定 · 非缺陷病历')
        expect(p.locator('.mq-vte')).to_contain_text('合成初评缺失')
        expect(p.locator('.mq-vte')).to_contain_text('合成手工判断')
        expect(p.locator('.mq-vte')).not_to_contain_text('丙级')

    def test_vte_stage_selection_and_testing_reason(self):
        p=self.page
        self.start('vte','V-02，外科，，归档')
        risk=p.get_by_label('住院期间实际经历的风险阶段',exact=True)
        checks=p.locator('.mq-vte .qcf-status:visible')
        for choice,total in (('low',5),('high',7),('both',8)):
            risk.select_option(choice)
            expect(checks).to_have_count(total)
        for index in range(1,6):
            checks.nth(index).select_option('pass')
        checks.nth(6).select_option('na')
        checks.last.select_option('yes')
        self.click('提交本份送审')
        reason=p.get_by_label('中高危患者 VTE 检查送检说明',exact=True)
        expect(reason).to_be_focused()
        reason.fill('合成送检缺少记录')
        checks.nth(6).select_option('fail')
        expect(reason).to_have_value('')
        reason.fill('合成项目不符合说明')
        checks.nth(6).select_option('na')
        expect(reason).to_have_value('合成送检缺少记录')
        reason.fill('合成记录无院内送检指征')
        self.shot('both')
        self.click('提交本份送审')
        self.click('审阅本批')
        expect(p.locator('tbody .mq-submitted')).to_have_count(1)
        self.click('审阅')
        expect(p.locator('#quality-workspace')).to_contain_text('人工判定 · 缺陷病历')
        expect(p.locator('.mq-vte')).to_contain_text('合成记录无院内送检指征')
        self.fill('审阅意见或整改要求','合成核对')
        self.click('审结，无需整改')
        self.click('‹ 返回检查安排')
        expect(p.locator('.mq-metric',has_text='已办结')).to_contain_text('1')

    def test_default_inspector_filter_and_department(self):
        self.save('people',dict(name='合成普通医生',employee_no='0019',department=self.a,
                               category='医生',status='在职'), self.now)
        p=self.page
        p.reload()
        self.click('派发检查')
        members=p.locator('.mq-people label:visible')
        scope=p.get_by_label('人员范围',exact=True)
        expect(scope).to_have_value('current')
        expect(members).to_have_count(1)
        expect(members.first).to_contain_text('测试医生 · 0001')
        members.first.click()
        p.get_by_label('所属科室',exact=True).select_option(label='内科')
        expect(members).to_have_count(0)
        expect(p.locator('#quality-workspace')).to_contain_text('已选 1 人 · 0001')
        scope.select_option('all')
        expect(members.first).to_contain_text('合成普通医生')
        members.first.click()
        scope.select_option('current')
        p.get_by_label('所属科室',exact=True).select_option('')
        self.fill('查找质控员','0001')
        expect(members).to_have_count(1)
        expect(members.first.locator('input')).to_be_checked()
        expect(p.locator('#quality-workspace')).to_contain_text('已选 1 人 · 0001')
        self.fill('查找质控员','0019')
        expect(members).to_have_count(0)

    def test_vte_excel_dispatch_unknown_and_monthly_review(self):
        p=self.page
        p.locator('tr',has_text='VTE 病历').get_by_role('button',name='派发',exact=True).click()
        expect(p.get_by_label('抽样单位',exact=True)).to_be_disabled()
        self.fill('名单来源','合成清单')
        self.fill('比例（%）','100')
        with p.expect_download() as download:
            self.click('下载模板')
        with download.value.path().open('rb') as stream:
            roster=load_workbook(stream)
        self.assertEqual(roster.active['E1'].value,'主治医师工号')
        roster.active.append(['V-03','外科','','归档','0001'])

        def upload(label,book):
            buf=BytesIO()
            book.save(buf)
            with p.expect_file_chooser() as selector:
                self.click(label)
            selector.value.set_files(dict(name='合成表.xlsx',buffer=buf.getvalue(),
                mimeType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'))
        upload('导入名单',roster)
        roster.close()
        expect(p.get_by_label('病历代号、科室',exact=False)).to_have_value('V-03\t外科\t\t归档\t0001')
        p.get_by_text('测试医生 · 0001',exact=True).click()
        self.click('预览分派')
        self.click('确认派发')
        with p.expect_download() as download:
            self.click('#1 测试医生 · 0001 · 1 条')
        with download.value.path().open('rb') as stream:
            book=load_workbook(stream)
        self.assertIn('主治医师工号  0001',book['任务清单']['C7'].value)
        sheet=book['检查结果']
        sheet['G7'],sheet['G8'],sheet['G9'],sheet['G14']='风险未明确','不符合','符合','是'
        sheet['I8']='合成评估缺失'
        upload('回收 Excel',book)
        expect(p.get_by_role('button',name='确认回收送审')).to_be_disabled()
        expect(p.locator('.mq-table')).to_contain_text('填写说明或原因')
        self.click('‹ 返回')
        sheet['I7']='合成风险无法确定'
        upload('回收 Excel',book)
        book.close()
        self.click('确认回收送审')
        self.click('审阅')
        expect(p.locator('.mq-vte .qcf-item:visible')).to_have_count(4)
        expect(p.locator('.mq-vte')).to_contain_text('合成风险无法确定')
        self.fill('审阅意见或整改要求','合成审阅记录')
        self.click('审结，无需整改')
        self.click('‹ 返回检查安排')
        with p.expect_download() as download:
            self.click('导出月报')
        with download.value.path().open('rb') as stream:
            report=load_workbook(stream)
        detail=report['VTE 明细']
        self.assertEqual(detail.max_row,7)
        self.assertEqual([detail[k+'7'].value for k in 'DEHIJKMNO'],
                         ['V-03','0001',None,None,None,None,'是','风险未明确','已审阅'])
        self.assertIn('合成风险无法确定',detail['L7'].value)
        report.close()

    def test_running_time_and_rule_share_a_finding(self):
        p=self.page
        self.start('running','QC-001，内科')
        rule=p.locator('.mq-run-rule[data-key="7"]')
        first=p.locator('[data-key="t01"]')
        expect(p.locator('.mq-run-group.is-current .qcf-grid button')).to_have_count(11)
        self.click('展开或收起基本原则')
        expect(p.locator('.mq-run-group.is-current .qcf-grid')).to_be_hidden()
        p.get_by_role('button', name='基本原则 0 / 11').click()
        expect(p.locator('.mq-run-group.is-current .qcf-grid')).to_be_visible()
        self.click('未见缺陷并继续')
        expect(p.locator('.mq-run-rule[data-key="2"]')).to_be_visible()
        self.click('时限检查')
        expect(first).to_contain_text('入院后 8 小时内')
        expect(p.locator('.mq-running input[type=datetime-local]')).to_have_count(0)
        self.click('超时完成')
        first.locator('.qcf-note').fill('合成首程迟写 4 小时')
        first.get_by_role('button',name='第 7 条 · 未查').click()
        expect(rule).to_be_visible()
        self.click('发现缺陷')
        self.click('首次病程录超时')
        self.click('关联第 7 条')
        expect(p.locator('.mq-running')).to_contain_text('问题 1')
        expect(p.locator('.mq-running')).to_contain_text('试算扣 5 分')
        self.click('80 条导航')
        self.click('已见缺陷')
        expect(p.locator('.mq-running .qcf-grid:visible button:visible')).to_have_count(1)
        self.shot('map-filter')
        p.locator('.mq-running .qcf-grid:visible button:visible').click()
        expect(rule.locator('.qcf-note')).to_have_value('首次病程录超时')
        self.click('时限检查')
        expect(first).to_contain_text('已关联')
        self.click('下一项')
        self.click('未到期')
        expect(p.locator('[data-key="t03"]')).to_be_visible()
        expect(p.locator('.mq-running')).to_contain_text('未到期 1')
        self.click('暂存本份')
        expect(p.locator('#toast')).to_have_text('本次检查已暂存')
        self.click('‹ 返回')
        self.click('继续检查')
        self.click('时限检查')
        expect(first).to_contain_text('已关联')
        expect(first.locator('.qcf-note')).to_have_value('合成首程迟写 4 小时')
        self.shot('linked')
        self.click('提交本份送审')
        expect(p.locator('.mq-run-rule[data-key="2"]')).to_be_visible()
        p.locator('.qcf-status').evaluate_all("""nodes=>nodes.filter(s=>!s.value).forEach(s=>{
          s.value='pass';s.dispatchEvent(new Event('change',{bubbles:true}));
        })""")
        self.click('提交本份送审')
        self.click('审阅本批')
        self.click('审阅')
        expect(p.locator('.mq-run-facts li')).to_have_count(1)
        expect(p.locator('.mq-run-facts li')).to_contain_text('超时完成')
        expect(p.locator('.mq-running')).to_contain_text('运行不判级')
        self.click('时限检查')
        expect(first.locator('.qcf-status')).to_be_disabled()
        expect(first).to_contain_text('已关联')
        expect(p.get_by_role('button',name='AI 辅助判定')).to_have_count(0)

    def test_running_local_suggestions_need_confirmation(self):
        p=self.page
        self.start('running','QC-002，内科')
        self.click('AI 辅助判定')
        self.fill('简述检查发现','两次医患沟通记录过于简单')
        self.click('生成建议')
        expect(p.locator('.mq-running')).to_contain_text('试算扣 4 分')
        self.click('核对建议')
        self.fill('建议数量（次）','3')
        expect(p.locator('.mq-running')).to_contain_text('试算扣 6 分')
        self.shot('suggest-review')
        self.click('取消')
        r=p.locator('.mq-run-rule[data-key="70"]')
        expect(r.locator('.qcf-status')).to_have_value('')
        self.click('核对建议')
        expect(p.get_by_label('建议数量（次）')).to_have_value('2')
        p.get_by_label('已核对原件、适用条件及数量').check()
        self.fill('建议数量（次）','3')
        expect(p.get_by_role('button',name='确认记录')).to_be_disabled()
        self.fill('建议数量（次）','2')
        p.get_by_label('已核对原件、适用条件及数量').check()
        self.click('确认记录')
        expect(r.locator('.qcf-status')).to_have_value('fail')
        expect(r.locator('.qcf-note')).to_have_value('记录简单或不规范')
        expect(r.locator('input[type=number]')).to_have_value('2')
        self.click('撤回本条结论')
        expect(r.locator('.qcf-status')).to_have_value('')
        self.click('AI 辅助判定')
        expect(p.get_by_label('简述检查发现')).to_have_value('')
        self.assertFalse(p.evaluate("()=>[localStorage,sessionStorage].some(s=>JSON.stringify(s).includes('医患沟通'))"))

    def test_all_direct_forms(self):
        p=self.page
        for key,n in [('running',107),('implant',8),('surgery',17),('critical',6),('archive',80)]:
            self.start(key,'QA-008，内科，01')
            status=p.locator('.qcf-status')
            expect(status).to_have_count(n)
            if key=='archive':
                expect(p.locator('.qcf-section[open]')).to_have_count(7)
                status.first.select_option('fail')
                p.locator('.qcf-note').first.fill('合成重度')
                self.click('提交本份送审')
                expect(status.nth(1)).to_be_focused()
                self.shot('archive')
            self.mark()
            if key=='archive':
                status.first.select_option('fail')
                p.locator('.qcf-note').first.fill('合成重度')
            self.click('提交本份送审')
            self.click('审阅本批')
            self.click('审阅')
            expect(p.locator('.qcf-status').first).to_be_disabled()
            if key=='archive':
                expect(p.locator('#quality-workspace')).to_contain_text('丙级')
                self.fill('审阅意见或整改要求','合成审阅')
            self.click('审结，无需整改')
            self.click('‹ 返回检查安排')
            expect(p.locator('.mq-metric')).to_have_count(6)

    def test_export_import_rectification_and_verification(self):
        p=self.page
        self.start('running','Q<01>，内科，1\nQ02，内科，2',False)
        with p.expect_download() as f:
            p.get_by_role('button',name='#1 测试医生 · 0001 · 2 条').click()
        with f.value.path().open('rb') as fp:
            book=load_workbook(fp)
        sheet=book['检查结果']
        for row in range(7,sheet.max_row+1):
            sheet.cell(row,7).value='符合'
        sheet.cell(7,7).value='缺陷'
        sheet.cell(7,9).value='合成核查问题 <b>仅文本</b>'
        output=BytesIO()
        book.save(output)
        book.close()
        with p.expect_file_chooser() as selector:
            self.click('回收 Excel')
        selector.value.set_files(dict(name='合成回收.xlsx',buffer=output.getvalue(),
            mimeType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'))
        self.click('确认回收送审')
        self.click('审阅')
        expect(p.locator('#quality-workspace')).to_contain_text('<b>仅文本</b>')
        self.fill('审阅意见或整改要求','请核实并落实整改')
        self.shot('review')
        self.click('登记下发整改')
        with p.expect_download() as notice:
            self.click('下载整改通知')
        self.assertIn('请核实并落实整改',notice.value.path().read_text(encoding='utf-8'))
        self.fill('原因分析','合成原因')
        self.fill('整改措施','合成措施')
        self.fill('落实及佐证位置','合成依据')
        self.click('登记回报，进入复核')
        self.fill('复核意见','合成核验通过')
        self.shot('verify')
        self.click('复核通过并销号')
        self.click('重置')
        expect(p.locator('.mq-verified')).to_have_count(1)
        self.click('‹ 返回检查安排')
        self.shot('home-progress')
        with p.expect_download() as report:
            self.click('导出月报')
        with report.value.path().open('rb') as fp:
            result=load_workbook(fp,read_only=True)
            self.assertEqual(len(result.sheetnames),3)
            result.close()


if __name__=='__main__':
    unittest.main()

