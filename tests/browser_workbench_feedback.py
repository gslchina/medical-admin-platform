"""Brief feedback must not block a consultation's return action at narrow widths."""
import unittest

from playwright.sync_api import expect

import browser_consultations as consultations
import browser_personnel_workspace as personnel


class WorkbenchFeedback(unittest.TestCase):
    base = consultations.ConsultationBrowser
    setUpClass = classmethod(base.setUpClass.__func__)
    tearDownClass = classmethod(base.tearDownClass.__func__)
    setUp, tearDown, save = base.setUp, base.tearDown, base.save
    enter, button, field, close = base.enter, base.button, base.field, base.close
    start, submit, phrase = base.start, base.submit, base.phrase
    enter_archive, upload = base.enter_archive, base.upload

    day, away = personnel.PersonnelWorkspace.day, personnel.PersonnelWorkspace.away

    def test_filter_can_be_cleared_while_save_feedback_is_visible(self):
        self.check_return(512, 384)

    def test_brief_feedback_keeps_the_reset_button_readable_with_a_due_notice(self):
        self.away(self.person, -12, -2)
        self.page.reload()
        expect(self.page.locator('[data-plan-overdue]')).to_be_visible()
        self.check_return(720, 450)

    def check_return(self, width, height):
        page = self.page
        self.enter_archive()
        self.upload('合成邀请.txt', b'synthetic invitation')
        self.close()
        page.locator('#consult-status').select_option('材料待补')
        self.button('detail')
        page.set_viewport_size(dict(width=width, height=height))
        self.upload('合成审批.txt', b'synthetic approval', '钉钉审批原档')
        self.close()
        toast = page.locator('#toast')
        expect(toast).to_have_text('原档已加密留存')
        expect(toast).to_be_visible()
        reset = page.locator('#consult-list [data-consult=reset]')
        expect(reset).to_be_visible()
        reset.evaluate("""el => {
            const r = el.getBoundingClientRect();
            window.scrollBy(0, r.y + r.height / 2 - (innerHeight - 48));
        }""")
        expect(reset).to_be_in_viewport(ratio=0.99)
        expect(toast).to_be_visible()
        self.assertTrue(reset.evaluate("""button => {
            const r = button.getBoundingClientRect();
            const msg = document.getElementById('toast').getBoundingClientRect();
            const below = r.top >= msg.bottom, above = r.bottom <= msg.top;
            return (above || below || r.right <= msg.left || r.left >= msg.right) &&
                button.contains(document.elementFromPoint((r.left+r.right)/2, (r.top+r.bottom)/2));
        }"""))
        self.assertTrue(toast.evaluate("""el => {
            const r = el.getBoundingClientRect();
            return getComputedStyle(el).pointerEvents === 'none' &&
                r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight &&
                [...document.querySelectorAll('.topbar button,.topbar summary,.topbar input')].every(b => {
                    if (b.closest('details:not([open])') && !b.matches('summary')) return true;
                    const t = b.getBoundingClientRect();
                    return !t.width || !t.height || r.bottom <= t.top || r.top >= t.bottom ||
                        r.right <= t.left || r.left >= t.right;
                });
        }"""))
        reset.click()
        expect(toast).to_be_visible()
        expect(page.locator('#consult-list')).to_contain_text('材料已齐')
