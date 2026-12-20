"""Static checks for the CRM user-administration page.

Run with the Staging image's env/bin/python; no database is needed. The server
module is loaded from the repository next to this file.
"""
import importlib.util
from pathlib import Path
import re
import unittest

from crm.api import session

source_dir = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("leadops_crm_user_admin", source_dir / "overrides" / "user_admin.py")
user_admin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(user_admin)


def read(name):
    return (source_dir / "overrides" / name).read_text(encoding="utf-8")


class UserAdminStaticTests(unittest.TestCase):
    def test_role_catalog_is_the_single_source_and_matches_the_workflow(self):
        catalog = {role["value"]: role for role in user_admin.TEAM_ROLE_CATALOG}
        self.assertEqual(list(catalog), ["ادمین کل", "مدیر ورتیکال", "مدیر پلتفرم", "کارشناس جذب", "کارشناس پلتفرم"])
        self.assertEqual(set(catalog), session.USER_ADMIN_ROLES)
        self.assertEqual({role for role, item in catalog.items() if item["kind"] in {"admin", "manager"}}, session.MANAGER_TEAM_ROLES | {"ادمین کل"})
        self.assertEqual({role for role, item in catalog.items() if item["kind"] == "specialist"}, session.SPECIALIST_TEAM_ROLES)
        self.assertEqual(set(user_admin.TEAM_LABELS), session.USER_TEAM_CODES)
        for item in catalog.values():
            expected_profile = "" if item["kind"] == "admin" else "مدیر ورتیکال" if item["kind"] == "manager" else "کارشناس جذب"
            self.assertEqual(item["profile"], expected_profile, item["value"])
            self.assertEqual(item["level"], {"admin": 0, "manager": 1, "specialist": 2}[item["kind"]])

    def test_crm_roles_follow_the_role_profiles(self):
        catalog = {role["value"]: role for role in user_admin.TEAM_ROLE_CATALOG}
        self.assertEqual(catalog["ادمین کل"]["crm_roles"], ["System Manager", "Sales Manager", "Vertical Manager"])
        for manager in ("مدیر ورتیکال", "مدیر پلتفرم"):
            self.assertEqual(catalog[manager]["crm_roles"], ["Sales Manager", "Vertical Manager"])
        for specialist in ("کارشناس جذب", "کارشناس پلتفرم"):
            self.assertEqual(catalog[specialist]["crm_roles"], ["Sales User", "Acquisition Specialist"])

    def test_expected_manager_role_keeps_platform_and_vertical_teams_separate(self):
        self.assertEqual(user_admin._expected_manager_role("کارشناس پلتفرم"), "مدیر پلتفرم")
        self.assertEqual(user_admin._expected_manager_role("کارشناس جذب"), "مدیر ورتیکال")

    def test_generated_password_is_long_and_unambiguous(self):
        for _ in range(25):
            password = user_admin.generate_strong_password()
            self.assertEqual(len(password), 16)
            self.assertTrue(re.search("[A-Z]", password) and re.search("[a-z]", password) and re.search("[0-9]", password))
            self.assertFalse(set("O0Il1") & set(password))

    def test_access_log_schema_is_admin_only(self):
        schema = user_admin.ACCESS_LOG_SCHEMA
        self.assertEqual(schema["name"], user_admin.ACCESS_LOG_DOCTYPE)
        self.assertEqual(schema["custom"], 1)
        self.assertEqual([field["fieldname"] for field in schema["fields"]], schema["field_order"])
        self.assertEqual([row["role"] for row in schema["permissions"]], ["System Manager"])

    def test_every_bulk_and_log_action_has_a_persian_label(self):
        for action in user_admin.BULK_ACTIONS:
            self.assertIn(f"bulk_{action}", user_admin.ACTION_LABELS)
        for action in ("create", "update", "transfer_reports", "reset_password", "revoke_sessions"):
            self.assertIn(action, user_admin.ACTION_LABELS)
        self.assertEqual(set(user_admin.FIELD_LABELS), set(user_admin.TRACKED_FIELDS) | {"password"})

    def test_history_lists_only_real_changes(self):
        # An untouched field may be stored as NULL before a save and as empty text after it.
        before = {field: None for field in user_admin.SNAPSHOT_FIELDS}
        before.update(first_name=" Staging ", enabled=1, time_zone="")
        after = dict(before, first_name="Staging", mobile_no="09121234567", time_zone="Asia/Kolkata")
        for field in user_admin.SNAPSHOT_FIELDS:
            if after[field] is None:
                after[field] = ""
        original = user_admin.get_system_timezone
        user_admin.get_system_timezone = lambda: "Asia/Kolkata"
        try:
            changes = user_admin._diff(before, after)
        finally:
            user_admin.get_system_timezone = original
        self.assertEqual([change["field"] for change in changes], ["mobile_no"])
        self.assertEqual((changes[0]["old"], changes[0]["new"]), ("—", "09121234567"))

    def test_page_reads_choices_from_the_server(self):
        page = read("UserAdminPage.vue")
        panel = read("UserEditPanel.vue")
        self.assertIn("crm.api.user_admin.get_user_admin_data", page)
        for endpoint in ("save_user", "get_user_access_log", "revoke_user_sessions"):
            self.assertIn(f"crm.api.user_admin.{endpoint}", panel)
        for endpoint in ("reset_user_password", "revoke_user_sessions", "bulk_update_users"):
            self.assertIn(f"crm.api.user_admin.{endpoint}", page)
        self.assertIn("roleCatalog.value.map((role) => ({ label: role.label, value: role.value }))", panel)
        # A new account has no history, and the history call needs a user.
        self.assertIn("if (!isCreate.value) history.reload()", panel)
        # The one-time password dialog is a reactive object; it opens by assignment, not as a ref.
        self.assertEqual(page.count("Object.assign(reveal, { open: true"), 2)
        self.assertNotIn("reveal.value =", page)
        self.assertIn("row.team_role = _team_role_of(row.name)", (source_dir / "overrides" / "user_admin.py").read_text(encoding="utf-8"))
        # The old pages repeated the team-role list by hand; it must live only on the server now.
        for source in (page, panel):
            self.assertNotIn("roleOptions = [", source)
        self.assertNotIn("OperationalUserPage", page + panel)

    def test_settings_page_uses_the_admin_page_for_system_managers_only(self):
        settings = read("Settings.vue")
        self.assertIn("UserAdminPage from '@/components/Settings/UserAdminPage.vue'", settings)
        self.assertIn("isSystemAdmin", settings)
        self.assertIn("isAdmin(session.user)", settings)
        for removed in ("OperationalUserPage", "EditOperationalUserPage", "Settings/Users.vue"):
            self.assertNotIn(removed, settings)

    def test_old_pages_are_removed_and_images_ship_the_new_ones(self):
        for removed in ("Users.vue", "OperationalUserPage.vue", "EditOperationalUserPage.vue"):
            self.assertFalse((source_dir / "overrides" / removed).exists(), removed)
        for dockerfile in ("Dockerfile", "Dockerfile.staging"):
            text = (source_dir / dockerfile).read_text(encoding="utf-8")
            for shipped in ("UserAdminPage.vue", "UserEditPanel.vue", "user_admin.py", "Settings.vue"):
                self.assertIn(shipped, text, dockerfile)
            # A build may delete a retired page, but must no longer copy one into the image.
            copies = [line for line in text.splitlines() if line.strip().startswith("COPY")]
            self.assertTrue(copies, dockerfile)
            for removed in ("Settings/Users.vue", "OperationalUserPage", "EditOperationalUserPage"):
                self.assertFalse(any(removed in line for line in copies), dockerfile)


if __name__ == "__main__":
    unittest.main(verbosity=2)
