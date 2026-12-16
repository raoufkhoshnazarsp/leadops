"""Static/API-option checks; run with the Staging image's env/bin/python."""
import importlib.util
from pathlib import Path
import unittest


source_dir = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("leadops_crm_session", source_dir / "overrides" / "session.py")
session = importlib.util.module_from_spec(spec)
spec.loader.exec_module(session)


class SalesWorkflowStaticTests(unittest.TestCase):
    def test_pdf_option_sets_are_exact(self):
        self.assertEqual(session.SALES_REJECTION_REASONS, {
            "آدرس سایت اشتباه یا غیرفعال است",
            "وضعیت اینماد اشتباه یا غیرفعال است",
            "تعداد محصولات ناکافی می‌باشد",
            "سبد خرید در سایت یافت نشد",
        })
        self.assertEqual(session.CONTACT_RESULTS, {
            "موفق", "علاقه‌مند به شرط قرارداد بهتر",
            "به دلیل همکاری با رقبا پیشنهاد همکاری رد شد",
            "با شرایط قرارداد فعلی مایل به همکاری نیستند",
            "امکان فروش اقساطی ندارند",
        })
        self.assertEqual(session.FAILED_CONTACT_RESULTS, {
            "بی‌پاسخ بار اول", "بی‌پاسخ بار دوم", "بی‌پاسخ بار سوم", "نیازمند پیگیری مجدد",
        })

    def test_negotiation_list_is_unchanged(self):
        self.assertEqual(session.NEGOTIATION_RESULTS, {
            "بدون نتیجه", "پاسخ نداد", "نیازمند پیگیری", "علاقه مند",
            "نیازمند تصمیم گیری", "رد پیشنهاد", "قرارداد با رقیب",
            "شرایط تجاری نامناسب", "موفق", "قبلاً فعال است",
        })

    def test_initial_actions_and_destinations(self):
        initial = session.SALES_ACTIONS_BY_STATUS["تخصیص داده شده"]
        self.assertEqual(initial, {
            "ارسال پیشنهاد رد به مدیر", "تماس برقرار شد", session.FAILED_CONTACT_ACTION,
            *session.HISTORICAL_LEAD_ACTIONS,
        })
        for action in session.HISTORICAL_LEAD_ACTIONS | {"ارسال پیشنهاد رد به مدیر"}:
            self.assertEqual(session.SALES_ACTIONS[action]["status"], "در انتظار بررسی مدیر")
        self.assertEqual(session.SALES_ACTIONS["تماس برقرار شد"]["status"], "تماس اولیه انجام شد")
        self.assertEqual(session.SALES_ACTIONS[session.FAILED_CONTACT_ACTION]["status"], "تلاش برای تماس")

    def test_new_previous_states_are_initial_only(self):
        new_states = session.HISTORICAL_LEAD_ACTIONS - {"قبلاً فعال است"}
        for status, actions in session.SALES_ACTIONS_BY_STATUS.items():
            if status == "تخصیص داده شده":
                self.assertTrue(new_states <= actions)
            else:
                self.assertTrue(new_states.isdisjoint(actions), status)

    def test_contact_results_are_separate(self):
        self.assertEqual(session.SALES_RESULTS_BY_ACTION["تماس برقرار شد"], session.CONTACT_RESULTS)
        self.assertEqual(session.SALES_RESULTS_BY_ACTION[session.FAILED_CONTACT_ACTION], session.FAILED_CONTACT_RESULTS)
        self.assertEqual(session.SALES_RESULTS_BY_ACTION["ارسال پیشنهاد رد به مدیر"], session.SALES_REJECTION_REASONS)
        self.assertEqual(session.SALES_RESULTS_BY_ACTION["مذاکره انجام شد"], session.NEGOTIATION_RESULTS)
        self.assertNotIn("تماس ناموفق", session.SALES_ACTIONS)

    def test_frontend_is_server_driven_and_specialist_recheck_is_hidden(self):
        source = (source_dir / "overrides" / "LeadWorkflowPanel.vue").read_text(encoding="utf-8")
        self.assertIn('v-if="isManager && canRequestRecheck"', source)
        self.assertNotIn('v-if="canRequestRecheck"', source)
        self.assertIn("formOptions.data?.sales_results_by_action", source)
        self.assertNotIn("if(evidence.value.website_state==='غیرفعال'){await call('crm.api.session.request_lead_recheck'", source)
        self.assertNotIn("تماس ناموفق',", source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
