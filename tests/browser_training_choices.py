"""Keep the visible identity paired with the action, including on narrow ledgers."""
import unittest
from unittest.mock import patch
from uuid import UUID

from playwright.sync_api import expect

import browser_medical_links as links
from medical_admin.office import Office, Training
from medical_admin.technology import Technology


class TrainingChoices(unittest.TestCase):
    base = links.MedicalLinks
    setUpClass = classmethod(base.setUpClass.__func__)
    tearDownClass = classmethod(base.tearDownClass.__func__)
    setUp, tearDown, save = base.setUp, base.tearDown, base.save
    change, visit = base.change, base.visit

    def courses(self):
        training = Training(self.store)
        self.title = '合成 <同题> ' + '培训与交班' * 18
        keys = []
        for tail, dept, start in [('111111ab12cd', self.a, self.now), ('222222ab12cd', self.b, self.now),
                                  ('333333de56fa', self.a, '')]:
            with patch('medical_admin.office.uuid') as ids:
                ids.uuid4.return_value = UUID('11111111-1111-4111-8111-' + tail)
                keys.append(self.change(training, 'task', entry=dict(
                    title=self.title, department=dept, start=start)))
        return keys

    def test_create_edit_cancel_and_follow_by_id(self):
        first, second, normal = self.courses()
        p = self.page
        self.visit('office')
        p.set_viewport_size(dict(width=512, height=384))
        p.locator('[data-office=new]').click()
        form = p.locator('#office-form')
        form.locator('[name=title]').fill('合成核对')
        form.locator('[name=related_kind]').select_option('training')
        choices = form.locator('[name=related_key]')
        for uid, code, department, date in [(first, first, '内科', '计划开始'),
                                            (second, second, '外科', '计划开始'),
                                            (normal, normal[-6:], '内科', '创建于')]:
            option = choices.locator(f'option[value="{uid}"]')
            label = option.text_content()
            expect(option).to_have_accessible_name(label)
            self.assertTrue(label.startswith('编号 ' + code + ' · ' + department), label)
            self.assertIn(date + ' ' + self.now, label)
            self.assertIn(self.title, label)
            choices.select_option(uid)
            expect(form.locator('#office-training-choice')).to_have_text(label)
        choices.select_option(second)
        form.locator('[type=submit]').click()
        expect(p.locator('#utility')).not_to_be_visible()
        p.locator('#office-search').fill('合成核对')
        details = p.locator('.office-task-detail')
        if not details.evaluate('d=>d.open'):
            details.locator('summary').first.click()
        link = p.locator('[data-office=related]')
        expect(link).to_contain_text(second)
        self.assertLessEqual(link.evaluate('e=>e.getBoundingClientRect().right'), 512)
        before = Office(self.store).read()
        p.locator('[data-office-edit]').first.press('Enter')
        expect(choices).to_have_value(second)
        expect(form.locator('#office-training-choice')).to_contain_text('外科')
        choices.select_option(first)
        p.once('dialog', lambda d: d.accept())
        p.keyboard.press('Escape')
        expect(p.locator('#utility')).not_to_be_visible()
        self.assertEqual(Office(self.store).read(), before)
        link.press('Enter')
        expect(p.locator('.training-drawer')).to_have_attribute('data-training-id', second)
        p.locator('#utility .return-office').press('Enter')
        expect(link).to_be_focused()

    def grants(self):
        second = self.save('people', dict(name='测试医生', employee_no='0002', department=self.a,
            category='医生', status='在职'), self.old)
        service = Technology(self.store)
        self.project = '合成康复功能评估与训练技术联合会诊项目'
        self.org = '合成运动障碍与神经功能康复联合诊疗中心'
        dept = self.save('departments', dict(name=self.org, category='临床', status='启用'), self.old)
        cat = self.change(service, 'catalog', entry=dict(code='MA-B', name=self.project))
        project = self.change(service, 'project', entry=dict(technology=cat, department=dept,
            owner=self.person, applied=self.now))
        return [self.change(service, 'authorization', entry=dict(project=project,
            person=person, scope='合成范围', effective=self.now)) for person in (self.person, second)]

    def test_grant_actions_identify_the_person_and_project_without_scrolling_away(self):
        keys = self.grants()
        self.visit('technology')
        p = self.page
        p.locator('[data-mt=tab][data-key=authorization]').click()
        for width, height in [(512, 384), (640, 360), (1440, 900)]:
            p.set_viewport_size(dict(width=width, height=height))
            for key, number in zip(keys, ('0001', '0002')):
                button = p.locator(f'#mt-content [data-mt=view-authorization][data-key="{key}"]')
                button.focus()
                button.press('Shift+Tab')
                p.keyboard.press('Tab')
                expect(button).to_be_focused()
                expect(button).to_have_accessible_name(f'查看 测试医生 · {number} · {self.project} · {self.org}')
                self.assertTrue(button.evaluate("""b=>{
                    const wrap=b.closest('.table-wrap'), r=b.getBoundingClientRect();
                    return wrap.scrollWidth<=wrap.clientWidth+1 && r.width>=44 && r.height>=44 &&
                      [b,...b.closest('tr').querySelectorAll('td:nth-child(-n+2) :is(strong,span)')]
                      .every(e=>{const t=e.getBoundingClientRect();
                        return t.left>=0 && t.right<=innerWidth &&
                          t.top>=document.querySelector('.topbar').getBoundingClientRect().bottom && t.bottom<=innerHeight});
                }"""))
                button.press('Enter')
                expect(p.locator('.mt-details')).to_contain_text('测试医生 · ' + number)
                p.keyboard.press('Escape')
                expect(button).to_be_focused()
