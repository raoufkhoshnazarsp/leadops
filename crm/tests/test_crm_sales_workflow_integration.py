"""Exercise real Staging Frappe documents and HTTP APIs with synthetic data only.

Run in the isolated Staging backend. Passwords are read from inherited container
variables and are never printed. No hostname other than crm-staging.local is allowed.
"""
import json
import http.cookiejar
import os
from pathlib import Path
import sys
import unittest
import uuid
import urllib.request

import frappe

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bootstrap_staging import stored_result_options
from crm.api.session import (
    CONTACT_RESULTS, FAILED_CONTACT_ACTION, FAILED_CONTACT_RESULTS,
    HISTORICAL_LEAD_ACTIONS, NEGOTIATION_RESULTS, SALES_REJECTION_REASONS,
    create_operational_user, get_lead_form_options, register_manager_decision,
    register_sales_action, request_lead_recheck, update_manual_evidence,
)

SITE = "crm-staging.local"
SPECIALIST = "staging-specialist@crm-staging.local"
MANAGER = "staging-manager@crm-staging.local"
FUTURE = "2099-12-30 10:00:00"
RESULT_FIELDS = [
    "name", "status", "lead_owner", "custom_negotiation_result",
    "custom_manager_decision", "custom_manager_review_status",
    "custom_manager_review_note", "custom_next_action_at", "custom_touched",
    "custom_first_touched_at", "custom_last_contact_at",
]


def api_call(opener, path, payload=None):
    request = urllib.request.Request(
        f"http://backend:8000{path}",
        data=None if payload is None else json.dumps(payload).encode(),
        headers={"Host": SITE, "Content-Type": "application/json"},
    )
    with opener.open(request, timeout=30) as response:
        return json.load(response)


class CRMSalesWorkflowIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert frappe.local.site == SITE, "Tests refuse to run outside the empty isolated Staging site"
        assert frappe.conf.db_host == "db", "Tests require the separate Staging database"
        assert frappe.conf.mute_emails, "Email must remain disabled in Staging"
        cls.created = []
        cls.checks = []
        frappe.set_user("Administrator")
        if not frappe.db.exists("User", MANAGER):
            create_operational_user(
                email=MANAGER, first_name="Staging Manager",
                password=os.environ["MANAGER_PASSWORD"], team_role="مدیر ورتیکال", vertical="Digital",
            )
        if not frappe.db.exists("User", SPECIALIST):
            create_operational_user(
                email=SPECIALIST, first_name="Staging Specialist",
                password=os.environ["SPECIALIST_PASSWORD"], team_role="کارشناس جذب",
                vertical="Digital", manager=MANAGER,
            )
        frappe.db.commit()
        options = get_lead_form_options()
        initial = options["sales_actions_by_status"]["تخصیص داده شده"]
        assert initial == [
            "ارسال پیشنهاد رد به مدیر", "تماس برقرار شد", FAILED_CONTACT_ACTION,
            "قبلاً فعال است", "قبلاً تأیید شده است", "قبلاً کنسل شده است",
        ], initial
        assert set(options["sales_results_by_action"]["تماس برقرار شد"]) == CONTACT_RESULTS
        assert set(options["sales_results_by_action"][FAILED_CONTACT_ACTION]) == FAILED_CONTACT_RESULTS
        assert options["sales_results_by_action"]["مذاکره انجام شد"] == sorted(NEGOTIATION_RESULTS)
        assert set(options["negotiation_results"]) == NEGOTIATION_RESULTS
        assert set(options["sales_rejection_reasons"]) == SALES_REJECTION_REASONS
        stored_options = frappe.get_meta("CRM Lead").get_field("custom_negotiation_result").options.splitlines()
        assert set(stored_result_options()) <= set(stored_options), "Every valid new result must be storable in Select"
        assert "پاسخ نداد" in stored_options
        cls.check("role-based API options and stored Select schema accept the exact requested values")
        cls.cookie_jar = http.cookiejar.CookieJar()
        cls.http = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cls.cookie_jar))
        login = api_call(
            cls.http, "/api/method/login",
            {"usr": SPECIALIST, "pwd": os.environ["SPECIALIST_PASSWORD"]},
        )
        assert login["message"] == "Logged In"
        session_cookies = {cookie.name: cookie.value for cookie in cls.cookie_jar}
        assert session_cookies.get("sid") and session_cookies["sid"] != "Guest"
        cls.check("synthetic specialist authenticates with its generated Staging password")

    @classmethod
    def check(cls, description):
        cls.checks.append(description)
        print(f"PASS: {description}", flush=True)

    def setUp(self):
        frappe.set_user(SPECIALIST)

    def tearDown(self):
        frappe.set_user("Administrator")

    def new_lead(self, status="تخصیص داده شده"):
        lead = frappe.get_doc({
            "doctype": "CRM Lead",
            "first_name": "Synthetic Test",
            "organization": f"Synthetic test {uuid.uuid4().hex[:12]}",
            "website": f"https://{uuid.uuid4().hex[:12]}.invalid",
            "email": "staging-test@crm-staging.local",
            "status": status,
            "lead_owner": SPECIALIST,
            "custom_owning_vertical": "Digital",
            "custom_category_fa": "گوشی موبایل",
            "custom_super_category_fa": "فناوری و الکترونیک",
        })
        lead.flags.leadops_assignment_authorized = True
        lead.insert(ignore_permissions=True)
        self.created.append(lead.name)
        frappe.db.commit()
        return lead.name

    def values(self, lead):
        return frappe.db.get_value("CRM Lead", lead, RESULT_FIELDS, as_dict=True)

    def assert_rejected(self, lead, expected_error, **action):
        before = self.values(lead)
        with self.assertRaises(expected_error):
            register_sales_action(lead=lead, **action)
        frappe.db.rollback()
        self.assertEqual(before, self.values(lead))
        self.check(f"rejected invalid action: {action['action']}")

    def test_01_all_manager_rejection_reasons_reach_manager(self):
        for reason in sorted(SALES_REJECTION_REASONS):
            with self.subTest(reason=reason):
                lead = self.new_lead()
                register_sales_action(lead=lead, action="ارسال پیشنهاد رد به مدیر", result=reason, note="Synthetic technical note")
                row = self.values(lead)
                self.assertEqual(row.status, "در انتظار بررسی مدیر")
                self.assertEqual(row.lead_owner, SPECIALIST)
                self.assertEqual(row.custom_manager_decision, "در انتظار تصمیم")
                self.assertEqual(row.custom_manager_review_status, "گزارش کارشناس — پیشنهاد رد لید")
                self.assertIn(reason, row.custom_manager_review_note)
                self.assertIn("Synthetic technical note", row.custom_manager_review_note)
                self.assertIsNone(row.custom_next_action_at)
                self.assertFalse(frappe.get_all("CRM Task", filters={"reference_docname": lead, "status": "Todo"}))
        self.check("all four rejection reasons preserve ownership, evidence and manager review")

    def test_02_all_successful_contact_results_use_current_destination(self):
        for result in sorted(CONTACT_RESULTS):
            with self.subTest(result=result):
                lead = self.new_lead()
                register_sales_action(lead=lead, action="تماس برقرار شد", result=result)
                row = self.values(lead)
                self.assertEqual(row.status, "تماس اولیه انجام شد")
                self.assertEqual(row.custom_negotiation_result, result)
                self.assertTrue(row.custom_touched)
                self.assertIsNotNone(row.custom_first_touched_at)
                self.assertIsNotNone(row.custom_last_contact_at)
        self.check("all five successful-contact outcomes save without changing the agreed destination")

    def test_03_all_failed_contact_results_create_followup(self):
        for result in sorted(FAILED_CONTACT_RESULTS):
            with self.subTest(result=result):
                lead = self.new_lead()
                register_sales_action(lead=lead, action=FAILED_CONTACT_ACTION, result=result, next_action_at=FUTURE)
                row = self.values(lead)
                self.assertEqual(row.status, "تلاش برای تماس")
                self.assertEqual(row.custom_negotiation_result, result)
                self.assertEqual(str(row.custom_next_action_at), FUTURE)
                tasks = frappe.get_all("CRM Task", filters={"reference_docname": lead, "status": "Todo"}, fields=["assigned_to", "due_date"])
                self.assertEqual(len(tasks), 1)
                self.assertEqual(tasks[0].assigned_to, SPECIALIST)
                self.assertEqual(str(tasks[0].due_date), FUTURE)
                register_sales_action(lead=lead, action="قبلاً فعال است")
                self.assertFalse(frappe.get_all("CRM Task", filters={"reference_docname": lead, "status": "Todo"}))
        self.check("all four failed-contact outcomes persist dates and close tasks on manager referral")

    def test_04_previous_states_require_initial_stage_and_manager(self):
        for action in sorted(HISTORICAL_LEAD_ACTIONS):
            with self.subTest(action=action):
                lead = self.new_lead()
                register_sales_action(lead=lead, action=action, result=action, note="Previously observed state for review")
                row = self.values(lead)
                self.assertEqual(row.status, "در انتظار بررسی مدیر")
                self.assertEqual(row.custom_negotiation_result, action)
                self.assertEqual(row.custom_manager_review_status, f"گزارش کارشناس — {action}")
                self.assertEqual(row.custom_manager_review_note, "Previously observed state for review")
                self.assertNotIn(action, row.custom_manager_review_note)
                for action_status in ("تلاش برای تماس", "تماس اولیه انجام شد"):
                    forbidden = self.new_lead(status=action_status)
                    self.assert_rejected(forbidden, frappe.ValidationError, action=action) if action != "قبلاً فعال است" else None
        self.check("all three previous-state actions refer to review; the two new ones are initial-only")

    def test_05_invalid_and_legacy_values_cannot_bypass_api(self):
        lead = self.new_lead()
        self.assert_rejected(lead, frappe.ValidationError, action="تماس ناموفق", result="پاسخ نداد", next_action_at=FUTURE)
        self.assert_rejected(lead, frappe.ValidationError, action="تماس برقرار شد", result="")
        self.assert_rejected(lead, frappe.ValidationError, action="تماس برقرار شد", result="پاسخ نداد")
        self.assert_rejected(lead, frappe.ValidationError, action="ارسال پیشنهاد رد به مدیر", result="موفق")
        self.assert_rejected(lead, frappe.ValidationError, action="قبلاً تأیید شده است", result="موفق")
        self.assert_rejected(lead, frappe.ValidationError, action=FAILED_CONTACT_ACTION, result="بی‌پاسخ بار اول")
        self.assert_rejected(lead, frappe.ValidationError, action=FAILED_CONTACT_ACTION, result="بی‌پاسخ بار اول", next_action_at="2000-01-01 00:00:00")
        negotiation_lead = self.new_lead(status="در حال مذاکره")
        self.assert_rejected(negotiation_lead, frappe.ValidationError, action="مذاکره انجام شد", result="بی‌پاسخ بار اول")
        register_sales_action(lead=negotiation_lead, action="مذاکره انجام شد", result="پاسخ نداد")
        self.assertEqual(self.values(negotiation_lead).custom_negotiation_result, "پاسخ نداد")
        self.check("arbitrary, cross-action and removed legacy results cannot be written through the API")

    def test_06_specialist_cannot_bypass_manager_or_delete_lead(self):
        lead = self.new_lead()
        with self.assertRaises(frappe.PermissionError):
            request_lead_recheck(lead=lead, reason="وضعیت فروش آنلاین اشتباه است")
        frappe.db.rollback()
        with self.assertRaises(frappe.PermissionError):
            register_manager_decision(lead=lead, action="رد از فروش مستقیم", reason="سایر")
        frappe.db.rollback()
        with self.assertRaises(frappe.PermissionError):
            frappe.delete_doc("CRM Lead", lead)
        frappe.db.rollback()
        self.assertEqual(self.values(lead).status, "تخصیص داده شده")
        frappe.set_user(MANAGER)
        request_lead_recheck(lead=lead, reason="وضعیت فروش آنلاین اشتباه است")
        self.assertEqual(self.values(lead).status, "نیازمند تکمیل مجدد اطلاعات")
        self.assertEqual(self.values(lead).lead_owner, SPECIALIST)
        self.check("specialist cannot bypass manager review; manager retains direct technical recheck")

    def test_07_evidence_edit_does_not_accidentally_create_manager_referral(self):
        lead = self.new_lead()
        update_manual_evidence(
            lead=lead, website_state="غیرفعال", checkout_status="", enamad_status="",
            purchase_flow_stage="", network_access_status="عدم دسترسی", note="No live website request in tests",
        )
        self.assertEqual(self.values(lead).status, "تخصیص داده شده")
        self.assertEqual(self.values(lead).custom_manager_decision, "در انتظار تصمیم")
        self.check("inactive-site evidence save no longer silently bypasses the specialist recheck restriction")

    def test_08_negotiation_results_unchanged_and_manager_makes_final_decision(self):
        lead = self.new_lead(status="در حال مذاکره")
        register_sales_action(lead=lead, action="مذاکره انجام شد", result="نیازمند پیگیری", next_action_at=FUTURE)
        self.assertEqual(self.values(lead).custom_negotiation_result, "نیازمند پیگیری")
        self.assertEqual(self.values(lead).status, "در حال مذاکره")
        referred = self.new_lead()
        register_sales_action(lead=referred, action="ارسال پیشنهاد رد به مدیر", result="سبد خرید در سایت یافت نشد")
        frappe.set_user(MANAGER)
        register_manager_decision(lead=referred, action="رد از فروش مستقیم", reason="کسب‌وکار غیرفعال است")
        self.assertEqual(self.values(referred).status, "مختومه بدون جذب")
        self.check("negotiation behavior stays intact and final business rejection remains a manager decision")

    def test_09_http_post_persists_and_reports_changed_values(self):
        lead = self.new_lead()
        response = api_call(self.http, "/api/method/crm.api.session.register_sales_action", {
            "lead": lead, "action": "تماس برقرار شد", "result": "موفق",
        })
        self.assertEqual(response["message"]["status"], "تماس اولیه انجام شد")
        self.assertEqual(self.values(lead).custom_negotiation_result, "موفق")
        self.check("authenticated HTTP registration and database persistence agree")


def main():
    os.chdir("/home/frappe/frappe-bench/sites")
    frappe.init(site=SITE, sites_path="/home/frappe/frappe-bench/sites")
    frappe.connect()
    try:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(CRMSalesWorkflowIntegrationTests)
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        if not result.wasSuccessful():
            raise SystemExit(1)
        frappe.set_user("Administrator")
        print(json.dumps({
            "site": frappe.local.site,
            "database_host": frappe.conf.db_host,
            "test_methods": result.testsRun,
            "synthetic_leads": len(CRMSalesWorkflowIntegrationTests.created),
            "assertions": CRMSalesWorkflowIntegrationTests.checks,
            "emails_muted": bool(frappe.conf.mute_emails),
        }, ensure_ascii=False, indent=2))
    finally:
        frappe.destroy()


if __name__ == "__main__":
    main()
