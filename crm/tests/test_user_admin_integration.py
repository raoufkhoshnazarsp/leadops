"""Exercise the CRM user-administration APIs on the isolated Staging site.

Only synthetic ``ua-*@crm-staging.local`` accounts and leads are created and all of
them are removed afterwards. Passwords are generated in memory and never printed.
No hostname other than crm-staging.local is contacted.
"""
import http.cookiejar
import json
import os
from pathlib import Path
import secrets
import sys
import time
import unittest
import urllib.error
import urllib.request
import uuid

import frappe
from frappe.utils.password import check_password

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crm.api import session, user_admin

SITE = "crm-staging.local"
PASSWORD = "Staging-Initial-" + secrets.token_hex(6)
SUFFIX = uuid.uuid4().hex[:6]
ADMIN, MGR1, MGR2, SPEC1, SPEC2, PM, PSPEC = (f"ua-{kind}-{SUFFIX}@{SITE}" for kind in ("admin", "mgr1", "mgr2", "spec1", "spec2", "pm", "pspec"))
PROFILE = dict(team_role="کارشناس جذب", vertical="Digital", manager=MGR1)


def api_call(opener, path, payload=None):
    request = urllib.request.Request(
        f"http://backend:8000{path}",
        data=None if payload is None else json.dumps(payload).encode(),
        headers={"Host": SITE, "Content-Type": "application/json"},
    )
    with opener.open(request, timeout=30) as response:
        return json.load(response)


def login(email, password):
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    assert api_call(opener, "/api/method/login", {"usr": email, "pwd": password})["message"] == "Logged In"
    return opener


class RequestScoped:
    """Call the API functions the way Production serves them: a request commits when it
    returns and is rolled back when it raises. Direct calls would otherwise share one
    transaction, and rolling back a refused call would also undo the successful steps
    that preceded it in the same test."""

    def __init__(self, module):
        self._module = module

    def __getattr__(self, name):
        target = getattr(self._module, name)
        if not callable(target):
            return target

        def call(*args, **kwargs):
            try:
                result = target(*args, **kwargs)
            except Exception:
                frappe.db.rollback()
                raise
            frappe.db.commit()
            return result

        return call


user_admin = RequestScoped(user_admin)


class UserAdminIntegrationTests(unittest.TestCase):
    checks = []

    @classmethod
    def check(cls, description):
        cls.checks.append(description)
        print(f"PASS: {description}", flush=True)

    @classmethod
    def remove_synthetic_rows(cls):
        """Delete every ``ua-*`` account, including leftovers of an interrupted run."""
        for attempt in range(5):
            try:
                frappe.db.commit()
                cls.delete_synthetic_rows()
                return
            except frappe.QueryDeadlockError:
                # A web worker was still writing a session row; start again on a fresh snapshot.
                frappe.db.rollback()
                time.sleep(attempt + 1)
        raise RuntimeError("The synthetic rows could not be removed")

    @classmethod
    def delete_synthetic_rows(cls):
        names = [row[0] for row in frappe.db.sql("select name from tabUser where name like %s", (f"ua-%@{SITE}",))]
        if not names:
            return
        rows = tuple(names)
        if frappe.db.table_exists(user_admin.ACCESS_LOG_DOCTYPE):
            frappe.db.sql("delete from `tabCRM User Access Log` where user in %s", (rows,))
        leads = [row[0] for row in frappe.db.sql("select name from `tabCRM Lead` where lead_owner in %s", (rows,))]
        if leads:
            frappe.db.sql("delete from tabToDo where reference_type='CRM Lead' and reference_name in %s", (tuple(leads),))
            frappe.db.sql("delete from `tabCRM Lead` where name in %s", (tuple(leads),))
        # Rows Frappe writes next to an account, and the feed entry of a forced logout.
        for table, column in (
            ("CRM Sales Hierarchy", "user"), ("Has Role", "parent"), ("Sessions", "user"),
            ("DocShare", "share_name"), ("DocShare", "user"), ("DefaultValue", "parent"),
            ("User Social Login", "parent"), ("Comment", "reference_name"),
            ("Notification Settings", "name"), ("Notification Type Preference", "parent"),
            ("Version", "docname"), ("Activity Log", "user"), ("CRM Notification", "to_user"),
        ):
            frappe.db.sql(f"delete from `tab{table}` where {column} in %s", (rows,))
        frappe.db.sql("delete from __Auth where name in %s", (rows,))
        frappe.db.sql("delete from tabUser where name in %s", (rows,))
        frappe.db.commit()

    @classmethod
    def setUpClass(cls):
        assert frappe.local.site == SITE, "Tests refuse to run outside the isolated Staging site"
        assert frappe.conf.db_host == "db", "Tests require the separate Staging database"
        assert frappe.conf.mute_emails, "Email must remain disabled in Staging"
        frappe.set_user("Administrator")
        cls.remove_synthetic_rows()
        # Production runs no migration, so the history DocType must install itself.
        user_admin.ensure_access_log_doctype()
        cls.assertTrue(frappe.db.table_exists(user_admin.ACCESS_LOG_DOCTYPE), "The history DocType exists after the first call")
        user_admin.save_user(email=ADMIN, first_name="UA Admin", password=PASSWORD, team_role="ادمین کل")
        for email, first_name in ((MGR1, "UA Manager One"), (MGR2, "UA Manager Two")):
            user_admin.save_user(email=email, first_name=first_name, password=PASSWORD, team_role="مدیر ورتیکال", vertical="Digital")
        for email in (SPEC1, SPEC2):
            user_admin.save_user(email=email, first_name="UA Specialist", password=PASSWORD, **PROFILE)
        user_admin.save_user(email=PM, first_name="UA Platform Manager", password=PASSWORD, team_role="مدیر پلتفرم", vertical="Platform")
        user_admin.save_user(email=PSPEC, first_name="UA Platform Specialist", password=PASSWORD, team_role="کارشناس پلتفرم", vertical="Platform", manager=PM)
        frappe.db.commit()
        cls.check("seven synthetic users created through the admin API; history DocType installed itself")

    @classmethod
    def tearDownClass(cls):
        frappe.set_user("Administrator")
        cls.remove_synthetic_rows()
        cls.assert_nothing_left()

    @classmethod
    def assert_nothing_left(cls):
        """No text column of any table may still hold a synthetic address."""
        text_types = ("varchar", "char", "text", "tinytext", "mediumtext", "longtext")
        for (table,) in frappe.db.sql("show tables"):
            for column in frappe.db.sql(f"show columns from `{table}`", as_dict=True):
                if column["Type"].startswith(text_types):
                    left = frappe.db.sql(f"select count(*) from `{table}` where `{column['Field']}` like %s", (f"ua-%@{SITE}",))[0][0]
                    if left:
                        raise AssertionError(f"{table}.{column['Field']} still holds {left} synthetic rows")

    def setUp(self):
        frappe.set_user("Administrator")

    def tearDown(self):
        frappe.set_user("Administrator")

    def new_lead(self, owner, status="تخصیص داده شده"):
        lead = frappe.get_doc({
            "doctype": "CRM Lead", "first_name": "Synthetic Test",
            "organization": f"Synthetic Test {uuid.uuid4().hex[:12]}",
            "website": f"https://{uuid.uuid4().hex[:12]}.invalid",
            "email": "staging-test@crm-staging.local", "status": "تخصیص داده شده", "lead_owner": owner,
            "custom_owning_vertical": "Digital", "custom_category_fa": "گوشی موبایل", "custom_super_category_fa": "فناوری و الکترونیک",
        })
        lead.flags.leadops_assignment_authorized = True
        lead.insert(ignore_permissions=True)
        if status != "تخصیص داده شده":
            # A lost lead needs a reason to pass the controller; the count only reads the stored status.
            frappe.db.set_value("CRM Lead", lead.name, "status", status, update_modified=False)
        frappe.db.commit()
        return lead.name

    def node(self, email):
        return frappe.db.get_value("CRM Sales Hierarchy", {"user": email}, ["reports_to", "is_group"], as_dict=True)

    def subtree(self, email):
        return set(session.get_allowed_team_users(email) or [email])

    def assert_rejected(self, expected, *args, **kwargs):
        with self.assertRaises(expected):
            user_admin.save_user(*args, **kwargs)

    def test_01_only_system_managers_may_use_the_apis(self):
        data = user_admin.get_user_admin_data()
        self.assertIn(ADMIN, [user["name"] for user in data["users"]])
        attempts = [
            (SPEC1, lambda: user_admin.get_user_admin_data()),
            (MGR1, lambda: user_admin.get_user_admin_data()),
            (SPEC1, lambda: user_admin.save_user(email=SPEC2, first_name="Nope", **PROFILE)),
            (MGR1, lambda: user_admin.get_user_access_log(SPEC1)),
            (MGR1, lambda: user_admin.bulk_update_users([SPEC1], "disable")),
            (SPEC1, lambda: user_admin.reset_user_password(SPEC1, generate=1)),
            (SPEC1, lambda: user_admin.revoke_user_sessions(SPEC1)),
        ]
        for caller, call in attempts:
            frappe.set_user(caller)
            with self.assertRaises(frappe.PermissionError):
                call()
        frappe.set_user("Administrator")
        opener = login(SPEC1, PASSWORD)
        for path, payload in (
            ("/api/method/crm.api.user_admin.get_user_admin_data", None),
            ("/api/method/crm.api.user_admin.reset_user_password", {"email": SPEC1, "generate": 1}),
        ):
            with self.assertRaises(urllib.error.HTTPError) as raised:
                api_call(opener, path, payload)
            self.assertEqual(raised.exception.code, 403)
        check_password(SPEC1, PASSWORD)
        admin_data = api_call(login(ADMIN, PASSWORD), "/api/method/crm.api.user_admin.get_user_admin_data")["message"]
        self.assertEqual([role["value"] for role in admin_data["roles"]], [role["value"] for role in user_admin.TEAM_ROLE_CATALOG])
        self.check("specialists and managers are refused by every API and over HTTP; a System Manager account is served")

    def test_02_data_lists_users_tree_and_lead_counts(self):
        data = user_admin.get_user_admin_data()
        by_name = {user["name"]: user for user in data["users"]}
        self.assertEqual(by_name[SPEC1]["team_role"], "کارشناس جذب")
        self.assertEqual(by_name[SPEC1]["crm_roles"], ["Acquisition Specialist", "Sales User"])
        self.assertEqual(by_name[SPEC1]["reports"], [])
        self.assertEqual(sorted(by_name[MGR1]["reports"]), [SPEC1, SPEC2])
        self.assertEqual(by_name[MGR1]["reports_count"], 2)
        self.assertEqual(by_name[ADMIN]["team_role"], "ادمین کل")
        self.assertIn("System Manager", by_name[ADMIN]["crm_roles"])
        self.assertFalse(by_name["Administrator"]["editable"])

        def find(nodes, user):
            for node in nodes:
                if node["user"] == user:
                    return node
                found = find(node["children"], user)
                if found:
                    return found
            return None

        root = find(data["tree"], "Administrator")
        self.assertIsNotNone(root)
        # The Staging seed accounts hang under the root as well, so this is a subset check.
        self.assertTrue({ADMIN, MGR1, MGR2, PM} <= {child["user"] for child in root["children"]}, root["children"])
        self.assertEqual({child["user"] for child in find(data["tree"], MGR1)["children"]}, {SPEC1, SPEC2})
        self.assertEqual({child["user"] for child in find(data["tree"], PM)["children"]}, {PSPEC})
        self.assertNotIn(SPEC1, data["unassigned"])
        self.assertEqual([team["value"] for team in data["teams"]], ["Digital", "Fashion", "FMCG", "Gold", "H&B", "Home", "Services", "Platform"])
        self.assertEqual(by_name[SPEC1]["custom_team_manager"], MGR1)
        self.assertEqual(by_name[ADMIN]["custom_team_manager"], "Administrator")
        # The page offers a direct manager through the normalized team role of each listed manager.
        managers = {row["name"]: row for row in data["managers"]}
        self.assertTrue(all(row["team_role"] in user_admin.MANAGER_TEAM_ROLES for row in data["managers"]), data["managers"])
        self.assertEqual((managers[MGR1]["team_role"], managers[MGR1]["custom_owning_vertical"]), ("مدیر ورتیکال", "Digital"))
        self.assertEqual(managers[PM]["team_role"], "مدیر پلتفرم")

        self.new_lead(SPEC1)
        self.new_lead(SPEC1, status="مختومه بدون جذب")
        after = {user["name"]: user for user in user_admin.get_user_admin_data()["users"]}
        self.assertEqual(after[SPEC1]["open_leads"], 1)
        self.assertEqual(after[SPEC1]["total_leads"], 2)
        self.check("one call returns roles, teams, users with reports, the team tree and per-user lead counts")

    def test_03_creation_sets_roles_and_records_history(self):
        self.assertTrue({"Sales User", "Acquisition Specialist"} <= set(frappe.get_roles(SPEC1)))
        self.assertNotIn("Sales Manager", frappe.get_roles(SPEC1))
        self.assertIn("System Manager", frappe.get_roles(ADMIN))
        log = user_admin.get_user_access_log(SPEC1)
        self.assertEqual(log[0]["action"], "create")
        self.assertEqual(log[0]["owner"], "Administrator")
        self.assertEqual(log[0]["actor"], "Administrator")
        self.assertTrue(any(row["label"] == "نقش در تیم" for row in log[0]["changes"]))
        self.assertTrue(any(row["new"] == "ادمین کل" for row in user_admin.get_user_access_log(ADMIN)[0]["changes"]))
        # The page asked for the history of an account it had just created; that call carries no user.
        self.assertEqual(user_admin.get_user_access_log(""), [])
        self.assertEqual(user_admin.get_user_access_log(), [])

        self.assert_rejected(frappe.ValidationError, email=f"ua-short-{SUFFIX}@{SITE}", first_name="Short", password="short", team_role="کارشناس جذب", vertical="Digital", manager=MGR1)
        self.assert_rejected(frappe.ValidationError, email=f"ua-bad-{SUFFIX}@{SITE}", first_name="Bad", password=PASSWORD, team_role="کارشناس جذب", vertical="Digital", manager=PM)
        self.assert_rejected(frappe.ValidationError, email=f"ua-bad2-{SUFFIX}@{SITE}", first_name="Bad", password=PASSWORD, team_role="کارشناس پلتفرم", vertical="Digital", manager=MGR1)
        self.assert_rejected(frappe.ValidationError, email=f"ua-bad3-{SUFFIX}@{SITE}", first_name="Bad", password=PASSWORD, team_role="ادمین کل", vertical="Digital")
        for kind in ("short", "bad", "bad2", "bad3"):
            self.assertFalse(frappe.db.exists("User", f"ua-{kind}-{SUFFIX}@{SITE}"))
        self.check("created users receive the roles of their team role; every creation is logged; invalid forms create nothing")

    def test_04_profile_update_is_saved_and_recorded(self):
        meta = user_admin.get_user_admin_data()["meta"]
        language = next((item["value"] for item in meta["languages"] if item["value"] != "fa"), "fa")
        time_zone = (meta["time_zones"] or [""])[0]
        user_admin.save_user(email=SPEC1, first_name="Updated", last_name="Specialist", middle_name="Mid", mobile_no="09120000000", phone="02100000000", language=language, time_zone=time_zone, **PROFILE)
        row = frappe.db.get_value("User", SPEC1, ["first_name", "middle_name", "mobile_no", "phone", "language", "time_zone"], as_dict=True)
        self.assertEqual((row.first_name, row.middle_name, row.mobile_no, row.phone, row.language, row.time_zone), ("Updated", "Mid", "09120000000", "02100000000", language, time_zone))
        check_password(SPEC1, PASSWORD)
        log = user_admin.get_user_access_log(SPEC1)
        self.assertEqual(log[0]["action"], "update")
        labels = {row["label"] for row in log[0]["changes"]}
        self.assertTrue({"نام", "نام میانی", "موبایل", "تلفن", "زبان"} <= labels, labels)
        self.assertNotIn("نقش در تیم", labels)
        mobile = next(row for row in log[0]["changes"] if row["label"] == "موبایل")
        self.assertEqual((mobile["old"], mobile["new"]), ("—", "09120000000"))
        self.assert_rejected(frappe.ValidationError, email=SPEC1, first_name="Updated", user_image="javascript:alert(1)", **PROFILE)
        self.check("profile fields are saved without touching the password, and only the changed fields are logged")

    def test_05_bulk_actions_preview_then_apply_all_or_nothing(self):
        preview = user_admin.bulk_update_users([SPEC1, SPEC2, MGR1], "set_manager", manager=MGR2, dry_run=1)
        self.assertFalse(preview["applied"])
        self.assertEqual(preview["count"], 2)
        results = {item["user"]: item for item in preview["results"]}
        self.assertTrue(results[SPEC1]["ok"] and results[SPEC2]["ok"])
        self.assertFalse(results[MGR1]["ok"])
        self.assertIn("کارشناس", results[MGR1]["reason"])
        with self.assertRaises(frappe.ValidationError):
            user_admin.bulk_update_users([SPEC1, SPEC2, MGR1], "set_manager", manager=MGR2, dry_run=0)
        self.assertEqual(frappe.db.get_value("User", SPEC1, "custom_team_manager"), MGR1)

        moved = user_admin.bulk_update_users([SPEC1, SPEC2], "set_manager", manager=MGR2, dry_run=0)
        self.assertTrue(moved["applied"])
        for email in (SPEC1, SPEC2):
            self.assertEqual(frappe.db.get_value("User", email, "custom_team_manager"), MGR2)
            self.assertEqual(self.node(email).reports_to, frappe.db.get_value("CRM Sales Hierarchy", {"user": MGR2}, "name"))
        self.assertEqual(user_admin.get_user_access_log(SPEC1)[0]["action"], "bulk_set_manager")

        blocked = {item["user"]: item for item in user_admin.bulk_update_users([MGR2, SPEC1], "disable", dry_run=1)["results"]}
        self.assertTrue(blocked[SPEC1]["ok"])
        self.assertFalse(blocked[MGR2]["ok"])
        self.assertIn("زیرمجموعه", blocked[MGR2]["reason"])
        with self.assertRaises(frappe.ValidationError):
            user_admin.bulk_update_users([MGR2, SPEC1], "disable", dry_run=0)
        self.assertTrue(frappe.db.get_value("User", SPEC1, "enabled"))

        user_admin.bulk_update_users([SPEC1], "disable", dry_run=0)
        self.assertFalse(frappe.db.get_value("User", SPEC1, "enabled"))
        self.assertEqual(user_admin.get_user_access_log(SPEC1)[0]["action"], "bulk_disable")
        user_admin.bulk_update_users([SPEC1], "enable", dry_run=0)
        self.assertTrue(frappe.db.get_value("User", SPEC1, "enabled"))
        self.assertEqual(user_admin.get_user_access_log(SPEC1)[0]["action"], "bulk_enable")
        for users, action, manager in (([], "disable", ""), ([SPEC1], "delete", ""), ([SPEC1], "set_manager", "")):
            with self.assertRaises(frappe.ValidationError):
                user_admin.bulk_update_users(users, action, manager=manager, dry_run=1)
        self.check("bulk actions report every affected user first, apply to all or none, and leave a log per user")

    def test_06_single_edit_moves_a_specialist_between_managers(self):
        result = user_admin.save_user(email=SPEC1, first_name="Updated", **PROFILE)
        self.assertFalse(result["is_new"])
        self.assertEqual(result["transferred_reports"], 0)
        self.assertEqual(frappe.db.get_value("User", SPEC1, "custom_team_manager"), MGR1)
        self.assertEqual(self.node(SPEC1).reports_to, frappe.db.get_value("CRM Sales Hierarchy", {"user": MGR1}, "name"))
        self.assertIn(SPEC1, self.subtree(MGR1))
        self.assertNotIn(SPEC1, self.subtree(MGR2))
        change = next(row for row in user_admin.get_user_access_log(SPEC1)[0]["changes"] if row["field"] == "custom_team_manager")
        self.assertEqual(change["new"], user_admin._user_label(MGR1))
        self.assertEqual(change["old"], user_admin._user_label(MGR2))
        self.check("editing one user moves the hierarchy node and logs the previous and new manager")

    def test_07_demoting_a_manager_transfers_the_reports(self):
        demoted = dict(first_name="UA Manager One", team_role="کارشناس جذب", vertical="Digital", manager=MGR2)
        self.assert_rejected(frappe.ValidationError, email=MGR1, **demoted)
        self.assert_rejected(frappe.ValidationError, email=MGR1, transfer_reports_to=MGR1, **demoted)
        self.assert_rejected(frappe.ValidationError, email=MGR1, transfer_reports_to=PSPEC, **demoted)
        self.assertEqual(frappe.db.get_value("User", MGR1, "custom_team_role_fa"), "مدیر ورتیکال")
        self.assertEqual(frappe.db.get_value("User", SPEC1, "custom_team_manager"), MGR1)

        result = user_admin.save_user(email=MGR1, transfer_reports_to=MGR2, **demoted)
        self.assertEqual(result["transferred_reports"], 1)
        self.assertEqual(frappe.db.get_value("User", MGR1, ["custom_team_role_fa", "custom_team_manager"], as_dict=True).custom_team_role_fa, "کارشناس جذب")
        self.assertEqual(frappe.db.get_value("User", MGR1, "custom_team_manager"), MGR2)
        self.assertEqual(int(self.node(MGR1).is_group), 0)
        self.assertNotIn("Sales Manager", frappe.get_roles(MGR1))
        self.assertEqual(frappe.db.get_value("User", SPEC1, "custom_team_manager"), MGR2)
        self.assertEqual(self.node(SPEC1).reports_to, frappe.db.get_value("CRM Sales Hierarchy", {"user": MGR2}, "name"))
        self.assertEqual(user_admin.get_user_access_log(SPEC1)[0]["action"], "transfer_reports")
        self.assertEqual(self.subtree(MGR2), {MGR2, MGR1, SPEC1, SPEC2})

        # A manager who leaves the team cannot keep reports from the old team.
        self.assert_rejected(frappe.ValidationError, email=MGR2, first_name="UA Manager Two", team_role="مدیر ورتیکال", vertical="Fashion")
        self.assert_rejected(frappe.ValidationError, email=MGR2, first_name="UA Manager Two", team_role="مدیر ورتیکال", vertical="Fashion", transfer_reports_to=PM)
        self.assertEqual(frappe.db.get_value("User", MGR2, "custom_owning_vertical"), "Digital")
        self.check("demoting or relocating a manager is refused until the reports are handed to a valid manager, then moved together")

    def test_08_disable_logout_and_lockout_protection(self):
        with self.assertRaises(frappe.ValidationError):
            user_admin.save_user(email=MGR2, first_name="UA Manager Two", team_role="مدیر ورتیکال", vertical="Digital", enabled=0)

        frappe.db.sql(
            "insert into tabSessions (sid, sessiondata, user, lastupdate, status, ipaddress) values (%s, %s, %s, now(), %s, %s)",
            (f"ua-session-{SUFFIX}", "", SPEC1, "Logged In", "127.0.0.1"),
        )
        user_admin.revoke_user_sessions(SPEC1)
        self.assertEqual(frappe.db.count("Sessions", {"user": SPEC1}), 0)
        self.assertEqual(user_admin.get_user_access_log(SPEC1)[0]["action"], "revoke_sessions")

        frappe.set_user(ADMIN)
        self.assert_rejected(frappe.ValidationError, email=ADMIN, first_name="UA Admin", team_role="ادمین کل", enabled=0)
        self.assert_rejected(frappe.ValidationError, email=ADMIN, first_name="UA Admin", team_role="کارشناس جذب", vertical="Digital", manager=MGR2)
        # The acting admin keeps their own session; the logout button is the way out.
        with self.assertRaises(frappe.ValidationError):
            user_admin.revoke_user_sessions(ADMIN)
        frappe.set_user("Administrator")
        self.assertTrue(frappe.db.get_value("User", ADMIN, "enabled"))

        user_admin.save_user(email=PSPEC, first_name="UA Platform Specialist", team_role="کارشناس پلتفرم", vertical="Platform", manager=PM, enabled=0)
        self.assertFalse(frappe.db.get_value("User", PSPEC, "enabled"))
        self.assertEqual(frappe.db.count("Sessions", {"user": PSPEC}), 0)
        # The stored hash still verifies, which is why the lockout is checked through a real login.
        check_password(PSPEC, PASSWORD)
        with self.assertRaises((urllib.error.HTTPError, AssertionError)):
            login(PSPEC, PASSWORD)
        self.assert_rejected(frappe.ValidationError, email="Administrator", first_name="Root", team_role="ادمین کل")
        self.check("disabling needs the reports moved first, revokes sessions, blocks the next login, and nobody can lock themselves or the root account out")

    def test_09_password_reset_and_http_login(self):
        result = user_admin.reset_user_password(SPEC1, generate=1)
        generated = result["password"]
        self.assertGreaterEqual(len(generated), 12)
        check_password(SPEC1, generated)
        with self.assertRaises(Exception):
            check_password(SPEC1, PASSWORD)
        log = user_admin.get_user_access_log(SPEC1)
        self.assertEqual(log[0]["action"], "reset_password")
        self.assertNotIn(generated, json.dumps(log, ensure_ascii=False))
        with self.assertRaises(frappe.ValidationError):
            user_admin.reset_user_password(SPEC2, password="short")

        typed = "Typed-Reset-" + secrets.token_hex(4)
        self.assertEqual(user_admin.reset_user_password(SPEC2, password=typed)["password"], "")
        check_password(SPEC2, typed)
        self.assertEqual(api_call(login(SPEC1, generated), "/api/method/crm.api.session.get_lead_form_options")["message"]["sales_actions_by_status"]["تخصیص داده شده"][0], "ارسال پیشنهاد رد به مدیر")
        self.check("password reset replaces the credential, never logs it, and the user can sign in with the new password")


def main():
    os.chdir("/home/frappe/frappe-bench/sites")
    frappe.init(site=SITE, sites_path="/home/frappe/frappe-bench/sites")
    frappe.connect()
    try:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(UserAdminIntegrationTests)
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        if not result.wasSuccessful():
            raise SystemExit(1)
        frappe.set_user("Administrator")
        print(json.dumps({
            "site": frappe.local.site,
            "database_host": frappe.conf.db_host,
            "test_methods": result.testsRun,
            "assertions": UserAdminIntegrationTests.checks,
            "emails_muted": bool(frappe.conf.mute_emails),
        }, ensure_ascii=False, indent=2))
    finally:
        frappe.destroy()


if __name__ == "__main__":
    main()
