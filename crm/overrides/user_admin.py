"""System-admin management of CRM users: profile, team role, hierarchy and access history.

Every entry point is limited to System Managers. Each write runs in the caller's
request transaction, so a rejected change leaves the database untouched.
"""

import copy
import json
import re
import secrets
import string

import frappe
from frappe import _
from frappe.utils import get_system_timezone
from frappe.utils.password import update_password

from crm.api.session import (
	MANAGER_TEAM_ROLES,
	PLATFORM_MANAGER_ROLE,
	PLATFORM_SPECIALIST_ROLE,
	PLATFORM_TEAM,
	SPECIALIST_TEAM_ROLES,
	USER_ADMIN_ROLES,
	USER_TEAM_CODES,
	_require_user_admin,
)

ACCESS_LOG_DOCTYPE = "CRM User Access Log"
HIERARCHY_DOCTYPE = "CRM Sales Hierarchy"
ROOT_USER = "Administrator"
HIDDEN_USERS = {"leadops-integration@snapp-pay.local"}
ADMIN_ROLE = "ادمین کل"
VERTICAL_MANAGER_ROLE = "مدیر ورتیکال"
ACQUISITION_SPECIALIST_ROLE = "کارشناس جذب"
MANAGER_PROFILE = "مدیر ورتیکال"
SPECIALIST_PROFILE = "کارشناس جذب"
ADMIN_CRM_ROLES = ("System Manager", "Sales Manager", "Vertical Manager")
MANAGER_CRM_ROLES = ("Sales Manager", "Vertical Manager")
SPECIALIST_CRM_ROLES = ("Sales User", "Acquisition Specialist")
CRM_ROLE_NAMES = frozenset({*ADMIN_CRM_ROLES, *SPECIALIST_CRM_ROLES})
MIN_PASSWORD_LENGTH = 12
BULK_ACTIONS = ("set_manager", "enable", "disable")
EMAIL_PATTERN = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
IMAGE_PATH_PATTERN = re.compile(r"/(?:files|private/files)/[^\s\"'<>#?]+")

TEAM_LABELS = {
	"Digital": "دیجیتال",
	"Fashion": "مد و پوشاک",
	"FMCG": "کالای مصرفی",
	"Gold": "طلا",
	"H&B": "سلامت و زیبایی",
	"Home": "خانه و آشپزخانه",
	"Services": "خدمات",
	"Platform": "پلتفرم",
}

# The single source of the team roles shown in the admin page. The sets in
# crm.api.session keep driving the lead workflow; a static test asserts both agree.
#
# Frappe rebuilds the roles of a user from its role profile on every save, which
# drops any extra role. «ادمین کل» therefore has no profile and carries its
# roles directly, so that System Manager survives later saves.
TEAM_ROLE_CATALOG = [
	{"value": ADMIN_ROLE, "label": "ادمین کل", "kind": "admin", "level": 0, "teams": "", "profile": "", "crm_roles": list(ADMIN_CRM_ROLES)},
	{"value": VERTICAL_MANAGER_ROLE, "label": "مدیر ورتیکال", "kind": "manager", "level": 1, "teams": "vertical", "profile": MANAGER_PROFILE, "crm_roles": list(MANAGER_CRM_ROLES)},
	{"value": PLATFORM_MANAGER_ROLE, "label": "مدیر پلتفرم", "kind": "manager", "level": 1, "teams": "platform", "profile": MANAGER_PROFILE, "crm_roles": list(MANAGER_CRM_ROLES)},
	{"value": ACQUISITION_SPECIALIST_ROLE, "label": "کارشناس جذب", "kind": "specialist", "level": 2, "teams": "vertical", "profile": SPECIALIST_PROFILE, "crm_roles": list(SPECIALIST_CRM_ROLES)},
	{"value": PLATFORM_SPECIALIST_ROLE, "label": "کارشناس پلتفرم", "kind": "specialist", "level": 2, "teams": "platform", "profile": SPECIALIST_PROFILE, "crm_roles": list(SPECIALIST_CRM_ROLES)},
]
TEAM_ROLE_BY_VALUE = {role["value"]: role for role in TEAM_ROLE_CATALOG}

USER_LIST_FIELDS = [
	"name", "email", "enabled", "user_image", "first_name", "middle_name", "last_name", "full_name", "username",
	"mobile_no", "phone", "language", "time_zone", "user_type", "role_profile_name",
	"custom_owning_vertical", "custom_team_role_fa", "custom_team_manager", "last_login", "creation",
]

# Values compared before and after a save to produce the history entry.
TRACKED_FIELDS = [
	"first_name", "last_name", "middle_name", "mobile_no", "phone", "language", "time_zone", "user_image",
	"custom_team_role_fa", "custom_owning_vertical", "custom_team_manager", "enabled",
]
SNAPSHOT_FIELDS = [*TRACKED_FIELDS, "role_profile_name", "full_name"]

FIELD_LABELS = {
	"first_name": "نام",
	"last_name": "نام خانوادگی",
	"middle_name": "نام میانی",
	"mobile_no": "موبایل",
	"phone": "تلفن",
	"language": "زبان",
	"time_zone": "منطقه زمانی",
	"user_image": "عکس پروفایل",
	"custom_team_role_fa": "نقش در تیم",
	"custom_owning_vertical": "تیم سازمانی",
	"custom_team_manager": "مدیر مستقیم",
	"enabled": "وضعیت حساب",
	"password": "رمز عبور",
}

ACTION_LABELS = {
	"create": "ساخت کاربر",
	"update": "ویرایش کاربر",
	"transfer_reports": "انتقال زیرمجموعه",
	"reset_password": "بازنشانی رمز عبور",
	"revoke_sessions": "خروج از همه دستگاه‌ها",
	"bulk_set_manager": "تغییر گروهی مدیر مستقیم",
	"bulk_enable": "فعال‌سازی گروهی",
	"bulk_disable": "غیرفعال‌سازی گروهی",
}

ACCESS_LOG_SCHEMA = {
	"doctype": "DocType",
	"name": ACCESS_LOG_DOCTYPE,
	"module": "FCRM",
	"custom": 1,
	"engine": "InnoDB",
	"istable": 0,
	"issingle": 0,
	"editable_grid": 0,
	"quick_entry": 0,
	"track_changes": 0,
	"track_seen": 0,
	"sort_field": "creation",
	"sort_order": "DESC",
	"field_order": ["user", "action", "changes"],
	"fields": [
		{"fieldname": "user", "fieldtype": "Link", "label": "کاربر", "options": "User", "in_list_view": 1, "reqd": 1},
		{"fieldname": "action", "fieldtype": "Data", "label": "اقدام", "in_list_view": 1},
		{"fieldname": "changes", "fieldtype": "Code", "label": "تغییرات", "options": "JSON"},
	],
	"permissions": [{"role": "System Manager", "read": 1, "write": 1, "create": 1, "delete": 1, "export": 1}],
}


def _on(value):
	return str(value).strip().lower() in {"1", "true", "yes"}


def _text(value, limit=140):
	value = (value or "").strip()
	if len(value) > limit:
		frappe.throw(_("متن وارد‌شده بیش از حد طولانی است."))
	return value


def _parse_list(value):
	if not value:
		return []
	if isinstance(value, str):
		value = json.loads(value)
	return list(dict.fromkeys(str(item).strip().lower() for item in value if str(item).strip()))


def team_label(code):
	return TEAM_LABELS.get(code, code) if code else "—"


def role_label(role):
	return role or "تعیین‌نشده"


def _user_label(email):
	if not email:
		return "—"
	if email == ROOT_USER:
		return "Administrator"
	full_name = frappe.db.get_value("User", email, "full_name")
	return f"{full_name} — {email}" if full_name else email


def _status_label(enabled):
	return "فعال" if enabled else "غیرفعال"


def generate_strong_password(length=16):
	"""A random password without ambiguous characters; it always has upper, lower and digit characters."""
	ambiguous = set("O0Il1")
	alphabet = [char for char in string.ascii_letters + string.digits if char not in ambiguous]
	rng = secrets.SystemRandom()
	chars = [
		rng.choice([char for char in string.ascii_uppercase if char not in ambiguous]),
		rng.choice([char for char in string.ascii_lowercase if char not in ambiguous]),
		rng.choice([char for char in string.digits if char not in ambiguous]),
	]
	chars += [rng.choice(alphabet) for _ in range(length - len(chars))]
	rng.shuffle(chars)
	return "".join(chars)


def _expected_manager_role(team_role):
	"""The team role a specialist's direct manager must hold."""
	return PLATFORM_MANAGER_ROLE if team_role == PLATFORM_SPECIALIST_ROLE else VERTICAL_MANAGER_ROLE


def _normalized_team_role(name, stored_role, role_profile, roles):
	"""The team role the admin page shows for a user, including accounts created before the field existed."""
	if name == ROOT_USER or "System Manager" in roles:
		return ADMIN_ROLE
	if stored_role in USER_ADMIN_ROLES:
		return stored_role
	if role_profile == SPECIALIST_PROFILE:
		return ACQUISITION_SPECIALIST_ROLE
	if role_profile == MANAGER_PROFILE:
		return VERTICAL_MANAGER_ROLE
	return ""


def _team_role_of(email):
	"""The normalized team role of a stored user."""
	row = frappe.db.get_value("User", email, ["custom_team_role_fa", "role_profile_name"], as_dict=True) or {}
	return _normalized_team_role(email, row.get("custom_team_role_fa"), row.get("role_profile_name"), frappe.get_roles(email))


def _vertical_of(email):
	return (frappe.db.get_value("User", email, "custom_owning_vertical") or "").strip()


def _manager_row(email):
	"""The fields of a user that decide whether it can act as a direct manager."""
	email = (email or "").strip().lower()
	if not email:
		return None
	row = frappe.db.get_value(
		"User", email,
		["enabled", "custom_team_role_fa", "role_profile_name", "custom_owning_vertical"], as_dict=True,
	)
	if row:
		row.team_role = _normalized_team_role(email, row.custom_team_role_fa, row.role_profile_name, frappe.get_roles(email))
	return row


def _manager_options():
	"""Users allowed to act as a direct manager, enabled or not (the UI hides inactive ones).

	Every row carries the normalized ``team_role``; the page offers a manager only for a specialist of the same team scope.
	"""
	rows = frappe.get_all(
		"User",
		filters={"user_type": "System User", "name": ["not in", list(HIDDEN_USERS)]},
		or_filters={"custom_team_role_fa": ["in", list(MANAGER_TEAM_ROLES)], "role_profile_name": MANAGER_PROFILE},
		fields=["name", "full_name", "enabled", "user_image", "custom_owning_vertical", "custom_team_role_fa"],
		order_by="full_name asc",
	)
	for row in rows:
		row.team_role = _team_role_of(row.name)
	return [row for row in rows if row.team_role in MANAGER_TEAM_ROLES]


def _language_choices():
	try:
		rows = frappe.get_all("Language", fields=["name", "language_name"], order_by="language_name asc")
		if rows:
			return {row.name: row.language_name or row.name for row in rows}
	except Exception:  # noqa: BLE001 - the language list is a convenience, never a blocker
		frappe.log_error("CRM user admin: language list unavailable")
	return {"fa": "فارسی", "en": "English", "ar": "العربية"}


def _time_zones():
	try:
		from pytz import common_timezones

		return sorted(common_timezones)
	except Exception:  # noqa: BLE001
		return []


def _validate_assignment(team_role, vertical, manager, stored_manager="", email=None):
	"""Validate the role/team/manager triple of a changed position and return the normalized (vertical, manager).

	Specialists always follow a valid direct manager. Managers and «ادمین کل» keep the
	manager stored for them; the page does not edit that value.
	"""
	vertical = (vertical or "").strip()
	manager = (manager or "").strip().lower()
	if team_role not in TEAM_ROLE_BY_VALUE:
		frappe.throw(_("نقش انتخاب‌شده معتبر نیست."))
	if team_role != ADMIN_ROLE and vertical not in USER_TEAM_CODES:
		frappe.throw(_("تیم سازمانی معتبر را انتخاب کنید."))
	if team_role in {PLATFORM_MANAGER_ROLE, PLATFORM_SPECIALIST_ROLE} and vertical != PLATFORM_TEAM:
		frappe.throw(_("نقش پلتفرم فقط در تیم پلتفرم قابل استفاده است."))
	if team_role in {VERTICAL_MANAGER_ROLE, ACQUISITION_SPECIALIST_ROLE} and vertical == PLATFORM_TEAM:
		frappe.throw(_("برای تیم پلتفرم، نقش پلتفرم را انتخاب کنید."))
	if team_role in SPECIALIST_TEAM_ROLES:
		if manager == email:
			frappe.throw(_("کاربر نمی‌تواند مدیر مستقیم خودش باشد."))
		row = _manager_row(manager)
		if not row or not row.enabled or row.team_role != _expected_manager_role(team_role):
			frappe.throw(_("مدیر مستقیم انتخاب‌شده معتبر یا فعال نیست."))
		if row.custom_owning_vertical != vertical:
			frappe.throw(_("مدیر مستقیم و کارشناس باید در یک تیم باشند."))
		if not _node_name(manager):
			frappe.throw(_("جایگاه مدیر انتخاب‌شده در ساختار تیم تعریف نشده است."))
		return vertical, manager
	if team_role == ADMIN_ROLE and vertical:
		frappe.throw(_("«ادمین کل» به یک تیم مشخص وابسته نیست؛ تیم سازمانی را برای این نقش خالی بگذارید."))
	stored_manager = (stored_manager or "").strip().lower()
	return vertical, stored_manager if frappe.db.exists("User", stored_manager) else ROOT_USER


def _structure_issue(user, node):
	"""Why a stored position does not satisfy today's rules, or an empty string."""
	team_role, vertical, manager = user.team_role, user.custom_owning_vertical or "", user.custom_team_manager or ""
	if team_role not in TEAM_ROLE_BY_VALUE:
		return "نقش این کاربر در تیم تعیین‌نشده است."
	if not node:
		return "جایگاه این کاربر در ساختار تیم تعریف نشده است."
	if team_role == ADMIN_ROLE:
		return ""
	if not vertical:
		return "تیم سازمانی این کاربر انتخاب نشده است."
	if team_role in SPECIALIST_TEAM_ROLES:
		row = _manager_row(manager)
		if not row or not row.enabled or row.team_role != _expected_manager_role(team_role) or row.custom_owning_vertical != vertical:
			return "مدیر مستقیم این کاربر با قوانین نقش‌ها هم‌خوان نیست."
		if node.reports_to != _node_name(manager):
			return "جایگاه این کاربر در ساختار تیم با مدیر مستقیم هم‌خوان نیست."
	return ""


def ensure_access_log_doctype():
	"""Create the access-history DocType on first use.

	Production does not run ``bench migrate``, so the page installs its own
	``custom`` DocType the first time a System Manager opens it or writes to it.
	"""
	if frappe.db.exists("DocType", ACCESS_LOG_DOCTYPE):
		return False
	try:
		frappe.get_doc(copy.deepcopy(ACCESS_LOG_SCHEMA)).insert(ignore_permissions=True)
	except frappe.DuplicateEntryError:
		frappe.db.rollback()
		return False
	# Creating a DocType runs DDL, which commits implicitly; make that explicit.
	frappe.db.commit()
	return True


def _write_log(user, action, changes):
	ensure_access_log_doctype()
	frappe.get_doc({
		"doctype": ACCESS_LOG_DOCTYPE,
		"user": user,
		"action": action,
		"changes": json.dumps(changes, ensure_ascii=False),
	}).insert(ignore_permissions=True)


def _display_value(field, value):
	if field == "custom_team_role_fa":
		return role_label(value)
	if field == "custom_owning_vertical":
		return team_label(value)
	if field == "custom_team_manager":
		return _user_label(value)
	if field == "enabled":
		return _status_label(value)
	return value or "—"


def _comparable(field, value):
	"""A stored value as the history compares it: no value, empty text and padding are not changes."""
	if field == "enabled":
		return bool(value)
	if value is None:
		return ""
	return value.strip() if isinstance(value, str) else value


def _diff(before, after):
	changes = []
	for field in TRACKED_FIELDS:
		old, new = _comparable(field, before.get(field)), _comparable(field, after.get(field))
		if field == "time_zone" and not old and new == get_system_timezone():
			# Frappe stores the system time zone for an empty value; the admin did not change it.
			continue
		if old != new:
			changes.append({
				"field": field,
				"label": FIELD_LABELS[field],
				"old": _display_value(field, old),
				"new": _display_value(field, new),
			})
	return changes


def _creation_changes(values):
	changes = [{"label": "حساب کاربر", "old": "—", "new": "ساخته شد"}]
	for field in ("custom_team_role_fa", "custom_owning_vertical", "custom_team_manager"):
		if values[field]:
			changes.append({"field": field, "label": FIELD_LABELS[field], "old": "—", "new": _display_value(field, values[field])})
	return changes


def _snapshot(email):
	row = frappe.db.get_value("User", email, SNAPSHOT_FIELDS, as_dict=True) or {}
	return {field: row.get(field) for field in SNAPSHOT_FIELDS}


def _node_name(email):
	return frappe.db.get_value(HIERARCHY_DOCTYPE, {"user": email}, "name")


def _report_users(node):
	"""Users whose hierarchy node reports to ``node``."""
	if not node:
		return []
	return [user for user in frappe.get_all(HIERARCHY_DOCTYPE, filters={"reports_to": node}, pluck="user") if user]


def _creates_cycle(node, parent):
	"""Whether ``parent`` lies below ``node``; moving a node there would form a loop."""
	seen = set()
	while parent and parent not in seen:
		if node and parent == node:
			return True
		seen.add(parent)
		parent = frappe.db.get_value(HIERARCHY_DOCTYPE, parent, "reports_to")
	return False


def _clear_sessions(email):
	"""Sign a user out of every device. This commits, so it is always the last write.

	The acting admin keeps the current session when changing their own password.
	"""
	frappe.sessions.clear_sessions(user=email, keep_current=email == frappe.session.user, force=True)


def _transfer_plan(email, team_role, vertical, enabled):
	"""Split the direct reports into specialists and managers that cannot stay under the user."""
	specialists, managers = [], []
	for report in _report_users(_node_name(email)):
		if report == email:
			continue
		# An enabled «ادمین کل» leads every team; an enabled manager leads their own team.
		stays = enabled and (team_role == ADMIN_ROLE or (team_role in MANAGER_TEAM_ROLES and _vertical_of(report) == vertical))
		if not stays:
			(specialists if _team_role_of(report) in SPECIALIST_TEAM_ROLES else managers).append(report)
	return specialists, managers


def _validate_transfer(reports, new_manager, email):
	"""Choose the manager who takes specialist reports; it must lead the same team as each of them."""
	if not new_manager:
		frappe.throw(_("{0} کارشناس به این کاربر گزارش می‌دهند. مدیر جدید آن‌ها را انتخاب کنید.").format(len(reports)))
	new_manager = new_manager.strip().lower()
	if new_manager == email:
		frappe.throw(_("زیرمجموعه‌ها را نمی‌توان به همین کاربر منتقل کرد."))
	row = _manager_row(new_manager)
	if not row or not row.enabled or row.team_role not in MANAGER_TEAM_ROLES or not _node_name(new_manager):
		frappe.throw(_("مدیر جدید انتخاب‌شده معتبر یا فعال نیست."))
	for report in reports:
		if row.team_role != _expected_manager_role(_team_role_of(report)) or row.custom_owning_vertical != _vertical_of(report):
			frappe.throw(_("مدیر جدید باید مدیر فعال همان تیم زیرمجموعه‌ها باشد."))
	return new_manager


def _validate_manager_transfer(new_manager, email, reports):
	"""Choose who takes manager reports: only the root account or an «ادمین کل»."""
	new_manager = (new_manager or "").strip().lower()
	if not new_manager or new_manager == ROOT_USER:
		return ROOT_USER
	if (
		new_manager == email
		or new_manager in reports
		or not frappe.db.get_value("User", new_manager, "enabled")
		or _team_role_of(new_manager) != ADMIN_ROLE
		or not _node_name(new_manager)
	):
		frappe.throw(_("زیرمجموعه‌های مدیریتی را فقط Administrator یا یک «ادمین کل» فعال می‌تواند بر عهده بگیرد."))
	return new_manager


def _move_reports(reports, new_manager):
	"""Hand reports to another manager: their login field and hierarchy node move together."""
	target = _node_name(new_manager)
	if not target or not _node_name(ROOT_USER):
		frappe.throw(_("ساختار ریشه تیم فروش تعریف نشده است."))
	for report in reports:
		if report == new_manager:
			continue
		node = frappe.get_doc(HIERARCHY_DOCTYPE, {"user": report})
		node.reports_to = target
		if not frappe.db.exists("User", report):
			# A node left behind by a user removed elsewhere has no login field to move.
			node.save(ignore_permissions=True)
			continue
		before = _snapshot(report)
		user = frappe.get_doc("User", report)
		user.custom_team_manager = new_manager
		user.save(ignore_permissions=True)
		node.save(ignore_permissions=True)
		_write_log(report, "transfer_reports", _diff(before, _snapshot(report)))


def _editable_user(email):
	if email == ROOT_USER or email in HIDDEN_USERS:
		frappe.throw(_("این حساب با فرم مدیریت کاربران قابل ویرایش نیست."))
	if not frappe.db.exists("User", email):
		frappe.throw(_("کاربر انتخاب‌شده معتبر نیست."))
	if frappe.db.get_value("User", email, "user_type") != "System User":
		frappe.throw(_("فقط کاربران سیستمی را می‌توان با این فرم مدیریت کرد."))


def _validate_password(password):
	if len(password or "") < MIN_PASSWORD_LENGTH:
		frappe.throw(_("رمز باید حداقل {0} کاراکتر باشد.").format(MIN_PASSWORD_LENGTH))


def _apply_roles(user, team_role):
	"""Derive the CRM roles from the team role.

	A role profile rebuilds the roles from the profile inside ``User.validate``.
	Without a profile the roles are written directly.
	"""
	entry = TEAM_ROLE_BY_VALUE.get(team_role)
	if not entry:
		# An account without a team role keeps the roles and profile it already has.
		return
	user.role_profile_name = entry["profile"]
	if not entry["profile"]:
		user.roles = []
		for role in entry["crm_roles"]:
			user.append("roles", {"role": role})


@frappe.whitelist()
def get_user_admin_data():
	"""Return users, the team tree and the controlled choices for the admin page in one call."""
	_require_user_admin()
	ensure_access_log_doctype()
	users = frappe.get_all(
		"User",
		filters={"user_type": "System User", "name": ["not in", list(HIDDEN_USERS)]},
		fields=USER_LIST_FIELDS,
		order_by="full_name asc, name asc",
	)
	user_by_name = {user.name: user for user in users}
	names = list(user_by_name)
	roles_by_user = {}
	for row in frappe.get_all("Has Role", filters={"parenttype": "User", "parent": ["in", names]}, fields=["parent", "role"]):
		roles_by_user.setdefault(row.parent, []).append(row.role)
	nodes = frappe.get_all(
		HIERARCHY_DOCTYPE,
		fields=["name", "user", "full_name", "reports_to", "is_group"],
		order_by="lft asc",
	)
	node_by_user = {node.user: node for node in nodes if node.user}
	node_by_name = {node.name: node for node in nodes}
	reports_by_node = {}
	for node in nodes:
		if node.reports_to:
			reports_by_node.setdefault(node.reports_to, []).append(node.user)

	lead_counts = {}
	if names:
		for row in frappe.db.sql(
			"""select lead_owner as owner,
				sum(case when s.type in ('Won', 'Lost') then 0 else 1 end) as open_leads,
				count(*) as total_leads
				from `tabCRM Lead` l left join `tabCRM Lead Status` s on s.name = l.status
				where l.lead_owner in %s group by lead_owner""",
			(tuple(names),),
			as_dict=True,
		):
			lead_counts[row.owner] = row

	for user in users:
		roles = ["System Manager"] if user.name == ROOT_USER else list(roles_by_user.get(user.name, []))
		user.team_role = _normalized_team_role(user.name, user.custom_team_role_fa, user.role_profile_name, roles)
		user.crm_roles = sorted(role for role in roles if role in CRM_ROLE_NAMES)
		node = node_by_user.get(user.name)
		user.node = node.name if node else None
		user.is_group = bool(node.is_group) if node else False
		user.reports = [report for report in reports_by_node.get(node.name, []) if report] if node else []
		user.reports_count = len(user.reports)
		counts = lead_counts.get(user.name) or {}
		user.open_leads = int(counts.get("open_leads") or 0)
		user.total_leads = int(counts.get("total_leads") or 0)
		user.editable = user.name != ROOT_USER
		user.structure_issue = "" if user.name == ROOT_USER else _structure_issue(user, node)
		user.last_login = str(user.last_login) if user.last_login else ""
		user.creation = str(user.creation) if user.creation else ""

	def build(parent):
		tree = []
		for node in nodes:
			# A node whose parent is missing is shown as a root instead of disappearing.
			parent_name = node.reports_to if node.reports_to in node_by_name else None
			if parent_name != parent:
				continue
			user = user_by_name.get(node.user)
			tree.append({
				"node": node.name,
				"user": node.user,
				"label": user.full_name if user else node.full_name,
				"team_role": user.team_role if user else "",
				"vertical": user.custom_owning_vertical if user else "",
				"enabled": bool(user.enabled) if user else True,
				"children": build(node.name),
			})
		return tree

	return {
		"roles": TEAM_ROLE_CATALOG,
		"teams": [{"value": code, "label": label} for code, label in TEAM_LABELS.items()],
		"managers": _manager_options(),
		# Enabled «ادمین کل» accounts, offered as targets when manager reports move.
		"admins": [
			{"name": user.name, "full_name": user.full_name or user.name}
			for user in users if user.enabled and user.name != ROOT_USER and user.team_role == ADMIN_ROLE
		],
		"users": users,
		"tree": build(None),
		"unassigned": [name for name in names if name != ROOT_USER and name not in node_by_user],
		"actor": frappe.session.user,
		"meta": {
			"languages": [{"value": code, "label": label} for code, label in _language_choices().items()],
			"time_zones": _time_zones(),
			"system_time_zone": get_system_timezone(),
			"action_labels": ACTION_LABELS,
			"min_password_length": MIN_PASSWORD_LENGTH,
		},
	}


@frappe.whitelist(methods=["POST"])
def save_user(
	email,
	first_name,
	last_name="",
	middle_name="",
	mobile_no="",
	phone="",
	language="fa",
	time_zone="",
	user_image="",
	team_role="",
	vertical="",
	manager="",
	enabled=1,
	password="",
	transfer_reports_to="",
	transfer_managers_to="",
):
	"""Create or update a CRM user, its roles and its hierarchy node as one transaction.

	A changed role, team or direct manager is validated against the team rules and
	rewrites the hierarchy position. When those three are untouched, the stored
	position is kept as it is, even for older accounts that predate the rules.
	"""
	_require_user_admin()
	ensure_access_log_doctype()
	email = (email or "").strip().lower()
	first_name = _text(first_name, 80)
	last_name = _text(last_name, 80)
	middle_name = _text(middle_name, 80)
	mobile_no = _text(mobile_no, 40)
	phone = _text(phone, 40)
	language = (language or "").strip()
	time_zone = (time_zone or "").strip()
	user_image = (user_image or "").strip()
	team_role = (team_role or "").strip()
	vertical = (vertical or "").strip()
	manager = (manager or "").strip().lower()
	password = password or ""
	transfer_reports_to = (transfer_reports_to or "").strip().lower()
	transfer_managers_to = (transfer_managers_to or "").strip().lower()
	enabled = _on(enabled)
	if not EMAIL_PATTERN.fullmatch(email):
		frappe.throw(_("ایمیل معتبر وارد کنید."))
	if not first_name:
		frappe.throw(_("نام الزامی است."))
	if user_image and not IMAGE_PATH_PATTERN.fullmatch(user_image):
		frappe.throw(_("آدرس عکس پروفایل معتبر نیست."))
	if language and language not in _language_choices():
		frappe.throw(_("زبان انتخاب‌شده معتبر نیست."))
	if time_zone and time_zone not in _time_zones():
		frappe.throw(_("منطقه زمانی انتخاب‌شده معتبر نیست."))

	is_new = not frappe.db.exists("User", email)
	if is_new or password:
		_validate_password(password)

	before = None
	structure_changed = True
	disabling = False
	specialist_reports, manager_reports = [], []
	if is_new:
		vertical, manager = _validate_assignment(team_role, vertical, manager)
		language = language or "fa"
		# Left empty, the system time zone is applied on insert.
		time_zone = time_zone or ""
	else:
		_editable_user(email)
		before = _snapshot(email)
		stored_vertical = before["custom_owning_vertical"] or ""
		stored_manager = before["custom_team_manager"] or ""
		current_role = _normalized_team_role(email, before["custom_team_role_fa"], before["role_profile_name"], frappe.get_roles(email))
		structure_changed = (
			team_role != current_role
			or vertical != stored_vertical
			or (team_role in SPECIALIST_TEAM_ROLES and (manager or ROOT_USER) != (stored_manager or ROOT_USER))
		)
		# Disabling a leader also separates them from their reports.
		disabling = bool(before["enabled"]) and not enabled
		if structure_changed:
			vertical, manager = _validate_assignment(team_role, vertical, manager, stored_manager, email)
		else:
			vertical, manager = stored_vertical, stored_manager
		language = language or before["language"] or "fa"
		time_zone = time_zone or before["time_zone"] or ""
		if email == frappe.session.user and (not enabled or team_role != ADMIN_ROLE):
			frappe.throw(_("شما نمی‌توانید نقش یا وضعیت فعال بودن حساب خودتان را تغییر دهید."))
		if structure_changed or disabling:
			specialist_reports, manager_reports = _transfer_plan(email, team_role, vertical, enabled)
			if specialist_reports:
				transfer_reports_to = _validate_transfer(specialist_reports, transfer_reports_to, email)
			if manager_reports:
				transfer_managers_to = _validate_manager_transfer(transfer_managers_to, email, manager_reports)

	values = {
		"first_name": first_name,
		"last_name": last_name,
		"middle_name": middle_name,
		"mobile_no": mobile_no,
		"phone": phone,
		"language": language,
		"time_zone": time_zone,
		"user_image": user_image,
		"enabled": enabled,
		"custom_owning_vertical": "" if team_role == ADMIN_ROLE else vertical,
		"custom_team_role_fa": team_role,
		"custom_team_manager": manager,
	}
	if is_new:
		user = frappe.get_doc({"doctype": "User", "email": email, "send_welcome_email": 0, **values})
		_apply_roles(user, team_role)
		user.insert(ignore_permissions=True)
	else:
		user = frappe.get_doc("User", email)
		for field, value in values.items():
			setattr(user, field, value)
		_apply_roles(user, team_role)
		user.save(ignore_permissions=True)
	if password:
		update_password(email, password)

	# Reports leave first, so that the edited node can never be placed below itself.
	if specialist_reports:
		_move_reports(specialist_reports, transfer_reports_to)
	if manager_reports:
		_move_reports(manager_reports, transfer_managers_to)

	root = _node_name(ROOT_USER)
	if not root:
		frappe.throw(_("ساختار ریشه تیم فروش تعریف نشده است."))
	node_name = _node_name(email)
	node = frappe.get_doc(HIERARCHY_DOCTYPE, node_name) if node_name else frappe.get_doc({"doctype": HIERARCHY_DOCTYPE, "user": email})
	parent = _node_name(manager) or root
	# A specialist always follows the stored direct manager. A manager keeps its
	# stored parent until the position changes, or the parent node is gone.
	if is_new or team_role in SPECIALIST_TEAM_ROLES or structure_changed or not frappe.db.exists(HIERARCHY_DOCTYPE, node.reports_to):
		if _creates_cycle(node.name, parent):
			frappe.throw(_("این جایگاه در ساختار تیم حلقه می‌سازد؛ ابتدا زیرمجموعه‌ها را منتقل کنید."))
		node.reports_to = parent
	label = f"{values['custom_owning_vertical'] or 'All'} - {user.full_name}"
	name_changed = before is not None and before["full_name"] != user.full_name
	if not node_name or structure_changed or (name_changed and label != node.full_name):
		node.full_name = label
	node.is_group = 1 if team_role in {ADMIN_ROLE, *MANAGER_TEAM_ROLES} else 0
	if node_name:
		node.save(ignore_permissions=True)
	else:
		node.insert(ignore_permissions=True)

	changes = _creation_changes(values) if is_new else _diff(before, _snapshot(email))
	if password and not is_new:
		changes.append({"field": "password", "label": FIELD_LABELS["password"], "old": "—", "new": "تغییر کرد"})
	_write_log(email, "create" if is_new else "update", changes)

	if not enabled or (password and not is_new):
		_clear_sessions(email)
	return {
		"user": email,
		"full_name": user.full_name,
		"is_new": is_new,
		"transferred_reports": len(specialist_reports) + len(manager_reports),
		"changes": changes,
		"message": "کاربر با نقش و ساختار تیمی ثبت شد." if is_new else "اطلاعات و دسترسی‌های کاربر به‌روزرسانی شد.",
	}


@frappe.whitelist(methods=["POST"])
def reset_user_password(email, password="", generate=0):
	"""Set a new password for a user and end their open sessions; a generated password is returned exactly once."""
	_require_user_admin()
	ensure_access_log_doctype()
	email = (email or "").strip().lower()
	_editable_user(email)
	if _on(generate):
		password = generate_strong_password()
	_validate_password(password)
	update_password(email, password)
	_write_log(email, "reset_password", [{"field": "password", "label": FIELD_LABELS["password"], "old": "—", "new": "تغییر کرد"}])
	_clear_sessions(email)
	return {"user": email, "password": password if _on(generate) else ""}


@frappe.whitelist(methods=["POST"])
def revoke_user_sessions(email):
	"""Sign the user out of every device."""
	_require_user_admin()
	ensure_access_log_doctype()
	email = (email or "").strip().lower()
	_editable_user(email)
	if email == frappe.session.user:
		frappe.throw(_("برای خروج از حساب خودتان از دکمه خروج استفاده کنید."))
	_write_log(email, "revoke_sessions", [{"label": "نشست‌های فعال", "old": "باز", "new": "همه بسته شدند"}])
	_clear_sessions(email)
	return {"user": email, "message": "کاربر از همه دستگاه‌ها خارج شد."}


def _bulk_check(email, action, manager):
	"""Decide whether one user can take part in a bulk action, without writing anything."""
	result = {"user": email, "full_name": email, "ok": False, "reason": "", "change": ""}
	if email == ROOT_USER or email in HIDDEN_USERS or not frappe.db.exists("User", email):
		result["reason"] = "این حساب با اقدام گروهی قابل تغییر نیست."
		return result
	row = frappe.db.get_value(
		"User", email, ["full_name", "enabled", "user_type", "custom_owning_vertical", "custom_team_manager"], as_dict=True,
	)
	result["full_name"] = row.full_name or email
	if row.user_type != "System User":
		result["reason"] = "فقط کاربران سیستمی قابل تغییر هستند."
		return result
	team_role = _team_role_of(email)
	if action == "set_manager":
		target = _manager_row(manager)
		if team_role not in SPECIALIST_TEAM_ROLES:
			result["reason"] = "فقط کارشناسان مدیر مستقیم دارند."
		elif not _node_name(email):
			result["reason"] = "جایگاه این کاربر در ساختار تیم تعریف نشده است."
		elif row.custom_team_manager == manager:
			result["ok"], result["change"] = True, "بدون تغییر"
		elif not target or not _node_name(manager):
			result["reason"] = "جایگاه مدیر انتخاب‌شده در ساختار تیم تعریف نشده است."
		elif not target.enabled or target.team_role != _expected_manager_role(team_role) or target.custom_owning_vertical != row.custom_owning_vertical:
			result["reason"] = "مدیر انتخاب‌شده مدیر فعال همان تیم این کاربر نیست."
		else:
			result["ok"], result["change"] = True, f"مدیر مستقیم: {_user_label(row.custom_team_manager)} ← {_user_label(manager)}"
	elif action == "disable":
		if email == frappe.session.user:
			result["reason"] = "نمی‌توانید حساب خودتان را غیرفعال کنید."
		elif not row.enabled:
			result["ok"], result["change"] = True, "بدون تغییر"
		elif _report_users(_node_name(email)):
			result["reason"] = "زیرمجموعه دارد؛ ابتدا از ویرایش کاربر، زیرمجموعه‌ها را به مدیر دیگری منتقل کنید."
		else:
			result["ok"], result["change"] = True, "حساب غیرفعال می‌شود"
	else:
		result["ok"] = True
		result["change"] = "بدون تغییر" if row.enabled else "حساب فعال می‌شود"
	return result


@frappe.whitelist(methods=["POST"])
def bulk_update_users(users, action, manager="", dry_run=1):
	"""Preview or apply a bulk change; an apply either changes every user or none."""
	_require_user_admin()
	ensure_access_log_doctype()
	emails = _parse_list(users)
	action = (action or "").strip()
	manager = (manager or "").strip().lower()
	if action not in BULK_ACTIONS:
		frappe.throw(_("اقدام گروهی معتبر نیست."))
	if not emails:
		frappe.throw(_("حداقل یک کاربر را انتخاب کنید."))
	if action == "set_manager" and not manager:
		frappe.throw(_("مدیر مستقیم جدید را انتخاب کنید."))
	results = [_bulk_check(email, action, manager) for email in emails]
	if _on(dry_run):
		return {"applied": False, "results": results, "count": sum(1 for item in results if item["ok"])}
	blocked = [item for item in results if not item["ok"]]
	if blocked:
		frappe.throw(_(
			"هیچ تغییری اعمال نشد. این کاربرها قابل تغییر نیستند: {0}"
		).format("، ".join(f"{item['full_name']} ({item['reason']})" for item in blocked[:5])))

	disabled = []
	for item in results:
		if item["change"] == "بدون تغییر":
			continue
		email = item["user"]
		before = _snapshot(email)
		user = frappe.get_doc("User", email)
		if action == "set_manager":
			user.custom_team_manager = manager
		else:
			# A document save lets Frappe apply its own enable and disable handling.
			user.enabled = 1 if action == "enable" else 0
		user.save(ignore_permissions=True)
		if action == "set_manager":
			node = frappe.get_doc(HIERARCHY_DOCTYPE, {"user": email})
			node.reports_to = _node_name(manager)
			node.save(ignore_permissions=True)
		if action == "disable":
			disabled.append(email)
		_write_log(email, f"bulk_{action}", _diff(before, _snapshot(email)))
	for email in disabled:
		_clear_sessions(email)
	return {"applied": True, "results": results, "count": len(results)}


@frappe.whitelist()
def get_user_access_log(user="", limit=50):
	"""Return the recorded access history of one user, newest first."""
	_require_user_admin()
	email = (user or "").strip().lower()
	if not email or not frappe.db.exists("DocType", ACCESS_LOG_DOCTYPE):
		return []
	try:
		limit = max(1, min(int(limit), 200))
	except (TypeError, ValueError):
		limit = 50
	rows = frappe.get_all(
		ACCESS_LOG_DOCTYPE,
		filters={"user": email},
		fields=["name", "creation", "owner", "action", "changes"],
		order_by="creation desc, name desc",
		limit_page_length=limit,
	)
	actors = {row.owner for row in rows}
	actor_names = dict(frappe.get_all("User", filters={"name": ["in", list(actors)]}, fields=["name", "full_name"], as_list=True)) if actors else {}
	for row in rows:
		try:
			row.changes = json.loads(row.changes or "[]")
		except ValueError:
			row.changes = []
		row.action_label = ACTION_LABELS.get(row.action, row.action)
		row.actor = actor_names.get(row.owner, "Administrator" if row.owner == ROOT_USER else row.owner)
		row.creation = str(row.creation) if row.creation else ""
	return rows
