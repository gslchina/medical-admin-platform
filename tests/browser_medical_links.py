"""Exercise the visible evidence links without turning a reference into a decision."""
import secrets
import unittest
from unittest.mock import patch
from uuid import UUID

from playwright.sync_api import expect

import browser_workflow as bw
from medical_admin.office import Consultations, Training
from medical_admin.technology import Technology


class MedicalLinks(unittest.TestCase):
    setUpClass = classmethod(bw.WorkflowBrowser.setUpClass.__func__)
    tearDownClass = classmethod(bw.WorkflowBrowser.tearDownClass.__func__)
    setUp = bw.WorkflowBrowser.setUp
    tearDown = bw.WorkflowBrowser.tearDown
    save = bw.WorkflowBrowser.save

    def change(self, service, action, **payload):
        return service.change(dict(action=action, revision=service.read()['revision'], **payload))['id']

    def visit(self, route):
        self.page.locator(f'#nav a[href="#{route}"]').click()

    def close_to(self, button):
        self.page.keyboard.press('Escape')
        expect(self.page.locator('#utility')).not_to_be_visible()
        expect(button).to_be_focused()

    def test_missing_slots_stay_with_the_selected_hospital_and_allow_another_version(self):
        co = Consultations(self.store)
        partners = [dict(hospital='甲院', method='纸质', approval='待审批'),
                    dict(hospital='甲院 · 分院', method='钉钉', approval='已通过')]
        event = self.change(co, 'save', entry=dict(kind='MDT', department=self.a, planned=self.now,
            status='已举行', actual=self.now, partners=partners, cases=[dict(number='0001', discussed=True)]))
        self.visit('consultations')
        p = self.page
        detail = p.locator(f'[data-consult-row="{event}"] [data-consult=detail]')
        detail.click()
        form = p.locator('#consult-upload')
        select = form.locator('[name=slot]')
        hint = form.locator('#consult-slot-hint')
        phrase = secrets.token_urlsafe(24)

        def open_slot(index, missing):
            p.locator('#consult-detail [data-consult=attach]').nth(index).click()
            expect(select).to_have_value('邀请证明')
            expect(select).to_have_accessible_name('材料类别')
            if missing:
                expect(select).to_have_accessible_description('该院尚缺' + missing)
                expect(select).to_have_attribute('aria-describedby', 'consult-slot-hint')
                expect(hint).to_have_text('该院尚缺' + missing)
            else:
                expect(hint).to_have_count(0)
                self.assertIsNone(select.get_attribute('aria-describedby'))

        def upload(slot=None):
            if slot:
                select.select_option(slot)
            form.locator('[name=original]').set_input_files(
                dict(name='synthetic.txt', mimeType='text/plain', buffer=b'synthetic'))
            form.locator('[name=password]').fill(phrase)
            if form.locator('[name=confirm]').count():
                form.locator('[name=confirm]').fill(phrase)
            form.locator('[type=submit]').click()
            expect(p.locator('#consult-detail')).to_be_visible()

        open_slot(0, '邀请证明、纸质审批原档')
        upload()
        open_slot(0, '纸质审批原档')
        upload('纸质审批原档')
        open_slot(0, '')
        form.locator('[data-consult=back]').click()
        open_slot(1, '邀请证明、钉钉审批原档')
        upload()
        open_slot(1, '钉钉审批原档')
        upload()
        self.assertEqual(co.read()['items'][0]['missing'], ['会诊资料待归档', '甲院 · 分院 · 钉钉审批原档'])
        open_slot(1, '钉钉审批原档')
        upload('钉钉审批原档')
        open_slot(1, '')
        form.locator('[data-consult=back]').click()
        row = co.read()['items'][0]
        self.assertEqual(row['missing'], ['会诊资料待归档'])
        self.assertEqual(len(row['files']), 5)
        self.assertEqual([h['approval'] for h in row['partners']], ['待审批', '已通过'])

    def test_unspecified_method_shows_no_unavailable_approval_choice(self):
        co = Consultations(self.store)
        self.change(co, 'save', entry=dict(kind='外请来院', department=self.a, planned=self.now,
            partners=[dict(hospital='临时协作院')]))
        self.visit('consultations')
        p = self.page
        p.locator('[data-consult=detail]').click()
        p.locator('[data-consult=attach]').click()
        expect(p.locator('#consult-slot-hint')).to_have_text('该院尚缺邀请证明、审批原档')
        expect(p.locator('#consult-upload')).to_contain_text('请先在会诊记录中选择纸质或钉钉')
        expect(p.locator('#consult-upload [name=slot] option')).to_have_text(['邀请证明', '随附材料', '联系凭证', '审批截图'])

    def course(self, tail, result):
        tr = Training(self.store)
        # Control only the task UUID, leaving the session and the business writes untouched.
        with patch('medical_admin.office.uuid') as ids:
            ids.uuid4.return_value = UUID('11111111-1111-4111-8111-' + tail)
            key = self.change(tr, 'task', entry=dict(title='同题核对', department=self.a,
                expected=[self.person], subjects=['同日考核']))
        self.change(tr, 'session', id=key, entry=dict(date=self.now, people=[self.person]))
        self.change(tr, 'assess', id=key, attempts=[dict(date=self.now, person=self.person,
            subject='同日考核', result=result)])
        return key

    def test_short_lookup_disambiguates_equal_suffix_before_filters_and_returns(self):
        first = self.course('111111ab12cd', '未合格')
        other = self.course('222222ab12cd', '合格')
        normal = self.course('333333de56fa', '合格')
        tech = Technology(self.store)
        cat = self.change(tech, 'catalog', entry=dict(code='MA-A', name='合成技术'))
        key = self.change(tech, 'project', entry=dict(technology=cat, department=self.a,
            owner=self.person, applied=self.now, training=first))
        before = tech.read()
        self.visit('technology')
        p = self.page
        expect(p.locator('#mt-content tbody tr td').nth(1)).to_have_text('测试医生')
        p.locator(f'[data-mt=view-project][data-key="{key}"]').click()
        expect(p.locator('#utility .mt-details')).to_contain_text(first)
        p.locator('[data-mt=edit-project]').click()
        options = p.locator('#mt-form [name=training]')
        expect(options).to_have_value(first)
        for uid in (first, other):
            expect(options.locator(f'option[value="{uid}"]')).to_contain_text(uid)
        expect(options.locator(f'option[value="{normal}"]')).to_contain_text(normal[-6:])
        p.keyboard.press('Escape')
        self.visit('people/training')
        q = p.locator('#training-query')
        rows = p.locator('#training-list tbody tr')
        q.fill('同题核对')
        p.locator('#training-person').fill('0001')
        expect(rows).to_have_count(3)
        q.fill(' AB12CD ')
        expect(rows).to_have_count(2)
        for uid in (first, other):
            expect(rows.filter(has_text=uid)).to_have_count(1)
        p.locator('#training-state').select_option(label='待补考')
        expect(rows).to_have_count(1)
        expect(rows).to_contain_text(first)
        p.locator('#training-state').select_option(index=0)
        for uid, query, shown, state in ((first, first, first, '待补考'), (other, other, other, '完成'),
                                         (normal, normal[-6:], normal[-6:], '完成')):
            q.fill(query)
            expect(rows).to_have_count(1)
            expect(rows).to_contain_text(shown)
            expect(rows.locator('.training-status')).to_have_text(state)
            button = rows.locator('[data-tr=detail]').first
            button.press('Enter')
            expect(p.locator('.training-drawer')).to_have_attribute('data-training-id', uid)
            expect(p.locator('#training-detail')).to_contain_text(shown)
            self.close_to(button)
            expect(q).to_have_value(query)
        q.fill('ab12')
        expect(rows).to_have_count(0)
        q.fill('常规培训')
        expect(rows).to_have_count(3)
        p.locator('#training-department').select_option(self.b)
        expect(rows).to_have_count(0)
        self.assertEqual(tech.read(), before)

    def test_owner_number_and_grant_scope_explain_existing_cross_department_matches(self):
        second = self.save('people', dict(name='测试医生', employee_no='0002', department=self.a,
            category='医生', status='在职'), self.old)
        tech = Technology(self.store)
        cat = self.change(tech, 'catalog', entry=dict(code='MA-B', name='合成技术'))
        projects = [self.change(tech, 'project', entry=dict(technology=cat, department=dept,
            owner=person, applied=self.now)) for person, dept in [(self.person, self.b), (second, self.a)]]
        decision = [self.change(tech, 'authorization', entry=dict(project=projects[0],
            person=person, scope='合成范围', effective=self.now)) for person in (self.person, second)]
        before = tech.read()
        self.visit('technology')
        p = self.page
        for key, number in zip(projects, ('0001', '0002')):
            row = p.locator('#mt-content tbody tr').filter(has=p.locator(f'[data-key="{key}"]'))
            expect(row.locator('td').nth(1)).to_contain_text(number)
        p.locator('[data-mt=metric][data-key=active]').click()
        search = p.locator('#mt-query')
        dept = p.locator('#mt-department')
        for field in (search, dept):
            expect(field).to_have_attribute('aria-describedby', 'mt-auth-scope')
        rows = p.locator('#mt-content tbody tr')
        search.fill('0001')
        expect(rows).to_have_count(2)
        expect(p.locator('#mt-auth-scope')).to_contain_text('被授权人')
        expect(p.locator('#mt-auth-scope')).to_contain_text('项目负责人')
        expect(p.locator('#mt-auth-scope')).to_contain_text('项目科室')
        search.fill('0002')
        expect(rows).to_have_count(1)
        button = rows.locator('[data-mt=view-authorization]')
        expect(button).to_have_attribute('data-key', decision[1])
        button.press('Enter')
        expect(p.locator('#utility .mt-details')).to_contain_text('测试医生 · 0002 · 内科')
        self.close_to(button)
        dept.select_option(self.a)
        expect(rows).to_have_count(0)
        dept.select_option(self.b)
        expect(rows).to_have_count(1)
        expect(search).to_have_value('0002')
        p.locator('[data-mt=tab][data-key=project]').click()
        expect(p.locator('#mt-auth-scope')).to_have_count(0)
        self.assertEqual(tech.read(), before)
