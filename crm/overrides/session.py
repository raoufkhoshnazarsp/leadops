import json
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime
from frappe.utils.password import update_password

CRM_ALLOWED_ROLES = ["System Manager", "Sales Manager", "Sales User"]
CRM_ADMIN_USERS = {"ali.fadaei@snapppay.ir"}
MASS_ACQUISITION_OWNER = "morteza.rakhshandeh@snapppay.ir"
VERTICAL_MANAGERS = {
	"Digital": "alireza.mousavi@snapppay.ir",
	"Fashion": "sara.jazini@snapppay.ir",
	"FMCG": "ali.shahroudi@snapppay.ir",
	"Gold": "farshad.kiaei@snapppay.ir",
	"H&B": "masood.shiri@snapppay.ir",
	"Home": "sina.azarakhsh@snapppay.ir",
	"Services": "mohamadjavad.majlesi@snapppay.ir",
}
WEBSITE_STATES = {"فعال", "غیرفعال", "نامشخص"}
NOT_REVIEWABLE = "قابل بررسی نیست — سایت در دسترس نیست"
CHECKOUT_STATES = {"فعال و قابل تکمیل", "فعال اما ناقص", "فقط استعلام یا تماس", "غیرفعال", "پیدا نشد", "نامشخص", NOT_REVIEWABLE}
ENAMAD_STATES = {"معتبر", "منقضی", "تعلیق یا ابطال", "یافت نشد", "نیازمند بررسی", "نامشخص", NOT_REVIEWABLE}
PURCHASE_STAGES = {"صفحه محصول", "افزودن به سبد", "مشاهده سبد", "ثبت اطلاعات خریدار", "انتخاب ارسال", "انتخاب درگاه", "ورود به پرداخت", "تکمیل سفارش", "مسیر خرید پیدا نشد", "نامشخص", NOT_REVIEWABLE}
NETWORK_STATES = {"قابل دسترسی", "فقط از ایران", "فقط از خارج ایران", "عدم دسترسی", "نامشخص"}
PAYMENT_GATEWAYS = {"زرین‌پال", "آیدی‌پی", "زیبال", "نکست‌پی", "پی‌پینگ", "دیجی‌پی", "ترب‌پی", "به‌پرداخت ملت", "سداد", "پرداخت الکترونیک سامان", "ایران‌کیش", "پرداخت الکترونیک پاسارگاد", "تجارت الکترونیک پارسیان", "آسان پرداخت", "پرداخت نوین", "سپهر", "فن‌آوا", "تاپ", "پرداخت در محل", "سایر", "نامشخص"}
PURCHASE_ISSUES = {"سایت در دسترس نیست", "مسیر خرید پیدا نشد", "افزودن به سبد کار نمی‌کند", "سبد خرید خطا دارد", "ثبت اطلاعات خریدار خطا دارد", "انتخاب ارسال مشکل دارد", "درگاه پرداخت باز نمی‌شود", "پرداخت ناموفق است", "قیمت یا موجودی مشخص نیست", "اجبار به ثبت‌نام", "سرعت پایین", "نمایش موبایل نامناسب", "پیام خطای نامفهوم", "اعتماد یا اطلاعات تماس ناکافی", "مشکل خاصی مشاهده نشد", "سایر"}

RECHECK_REASON_SCOPES = {
	"آدرس سایت اشتباه یا ناقص": "validation",
	"سایت باز نمی‌شود یا پاسخ نمی‌دهد": "validation",
	"دسترسی سایت به شبکه یا موقعیت جغرافیایی محدود است": "validation",
	"وضعیت فروش آنلاین اشتباه است": "verification",
	"مسیر خرید پیدا نشد": "verification",
	"مسیر خرید یا پرداخت خراب است": "verification",
	"درگاه‌های پرداخت اشتباه یا ناقص است": "verification",
	"وضعیت اینماد اشتباه یا ناقص است": "verification",
	"اطلاعات تماس یا آدرس ناقص است": "verification",
	"دسته‌بندی کسب‌وکار اشتباه است": "verification",
	"UI/UX خرید ضعیف است": "verification",
	"نیازمند ارزیابی مجدد امتیازها": "verification",
}
LEGACY_CONTROLLED_VALUES = {
	"custom_checkout_status": {"قابل دسترسی": "فعال و قابل تکمیل", "فعال": "فعال و قابل تکمیل", "ندارد": "پیدا نشد"},
	"custom_website_state": {"up": "فعال", "down": "غیرفعال", "unknown": "نامشخص"},
	"custom_enamad_status": {"نشان مشاهده شد | تاریخ اعتبار نامشخص": "نیازمند بررسی", "نشان مشاهده شد": "نیازمند بررسی", "مشاهده نشد": "یافت نشد"},
	"custom_purchase_flow_stage": {"تسویه‌حساب": "ورود به پرداخت", "سبد خرید": "مشاهده سبد", "محصول": "صفحه محصول"},
	"custom_network_access_status": {"دسترسی موفق از VPS خارج ایران": "قابل دسترسی", "نیازمند بررسی از نقطه شبکه ایران": "نامشخص"},
}

PLATFORM_TEAM = "Platform"
PLATFORM_MANAGER_ROLE = "مدیر پلتفرم"
PLATFORM_SPECIALIST_ROLE = "کارشناس پلتفرم"
MANAGER_TEAM_ROLES = {"مدیر ورتیکال", PLATFORM_MANAGER_ROLE}
SPECIALIST_TEAM_ROLES = {"کارشناس جذب", PLATFORM_SPECIALIST_ROLE}
USER_ADMIN_ROLES = {"ادمین کل", *MANAGER_TEAM_ROLES, *SPECIALIST_TEAM_ROLES}
USER_TEAM_CODES = {*VERTICAL_MANAGERS, PLATFORM_TEAM}


def _require_user_admin():
	roles = set(frappe.get_roles(frappe.session.user))
	if frappe.session.user != "Administrator" and "System Manager" not in roles:
		frappe.throw(_("فقط مدیر سامانه اجازه مدیریت کاربران را دارد."), frappe.PermissionError)


@frappe.whitelist()
def get_user_admin_options():
	"""Return the controlled choices used by the operational user form."""
	_require_user_admin()
	managers = frappe.get_all(
		"User",
		filters={"enabled": 1, "custom_team_role_fa": ["in", list(MANAGER_TEAM_ROLES)]},
		fields=["name", "full_name", "custom_owning_vertical", "custom_team_role_fa"],
		order_by="full_name asc",
	)
	users = frappe.get_all(
		"User",
		filters={"user_type": "System User"},
		fields=["name", "first_name", "last_name", "full_name", "enabled", "user_image", "role_profile_name", "custom_owning_vertical", "custom_team_role_fa", "custom_team_manager"],
		order_by="full_name asc",
	)
	visible_users = []
	for row in users:
		if row.name in {"Administrator", "leadops-integration@snapp-pay.local"}:
			continue
		if "System Manager" in frappe.get_roles(row.name):
			row.custom_team_role_fa = "ادمین کل"
		visible_users.append(row)
	return {
		"verticals": list(VERTICAL_MANAGERS),
		"teams": list(VERTICAL_MANAGERS) + [PLATFORM_TEAM],
		"managers": managers,
		"users": visible_users,
		"roles": list(USER_ADMIN_ROLES),
	}


@frappe.whitelist(methods=["POST"])
def create_operational_user(
	email: str,
	first_name: str,
	last_name: str = "",
	password: str = "",
	team_role: str = "کارشناس جذب",
	vertical: str = "",
	manager: str = "",
):
	"""Create a login, CRM role and hierarchy node as one transaction."""
	_require_user_admin()
	email = (email or "").strip().lower()
	first_name = (first_name or "").strip()
	last_name = (last_name or "").strip()
	password = password or ""
	team_role = (team_role or "").strip()
	vertical = (vertical or "").strip()
	manager = (manager or "").strip().lower()
	if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
		frappe.throw(_("ایمیل معتبر وارد کنید."))
	if not first_name:
		frappe.throw(_("نام الزامی است."))
	if len(first_name) > 80 or len(last_name) > 80:
		frappe.throw(_("نام یا نام خانوادگی بیش از حد طولانی است."))
	if team_role not in USER_ADMIN_ROLES:
		frappe.throw(_("نقش انتخاب‌شده معتبر نیست."))
	if len(password) < 12:
		frappe.throw(_("رمز اولیه باید حداقل ۱۲ کاراکتر باشد."))
	if frappe.db.exists("User", email):
		frappe.throw(_("کاربری با این ایمیل از قبل وجود دارد."))
	if team_role != "ادمین کل" and vertical not in USER_TEAM_CODES:
		frappe.throw(_("تیم سازمانی معتبر را انتخاب کنید."))
	if team_role in {PLATFORM_MANAGER_ROLE, PLATFORM_SPECIALIST_ROLE} and vertical != PLATFORM_TEAM:
		frappe.throw(_("نقش پلتفرم فقط در تیم پلتفرم قابل استفاده است."))
	if team_role in {"مدیر ورتیکال", "کارشناس جذب"} and vertical == PLATFORM_TEAM:
		frappe.throw(_("برای تیم پلتفرم، نقش پلتفرم را انتخاب کنید."))
	if team_role in SPECIALIST_TEAM_ROLES:
		if not manager:
			frappe.throw(_("مدیر مستقیم کارشناس را انتخاب کنید."))
		manager_row = frappe.db.get_value(
			"User", manager,
			["enabled", "custom_team_role_fa", "custom_owning_vertical"],
			as_dict=True,
		)
		expected_manager_role = PLATFORM_MANAGER_ROLE if team_role == PLATFORM_SPECIALIST_ROLE else "مدیر ورتیکال"
		if not manager_row or not manager_row.enabled or manager_row.custom_team_role_fa != expected_manager_role:
			frappe.throw(_("مدیر مستقیم انتخاب‌شده معتبر یا فعال نیست."))
		if manager_row.custom_owning_vertical != vertical:
			frappe.throw(_("مدیر مستقیم و کارشناس باید در یک ورتیکال باشند."))
	else:
		manager = "Administrator"

	profile = "مدیر ورتیکال" if team_role == "ادمین کل" or team_role in MANAGER_TEAM_ROLES else "کارشناس جذب"
	user = frappe.get_doc({
		"doctype": "User",
		"email": email,
		"first_name": first_name,
		"last_name": last_name,
		"enabled": 1,
		"send_welcome_email": 0,
		"language": "fa",
		"role_profile_name": profile,
		"custom_owning_vertical": "" if team_role == "ادمین کل" else vertical,
		"custom_team_role_fa": team_role,
		"custom_team_manager": manager,
	}).insert(ignore_permissions=True)
	if team_role == "ادمین کل":
		user.add_roles("System Manager", "Sales Manager", "Vertical Manager")
	update_password(email, password)

	root = frappe.db.get_value("CRM Sales Hierarchy", {"user": "Administrator"}, "name")
	parent = frappe.db.get_value("CRM Sales Hierarchy", {"user": manager}, "name") or root
	if not parent:
		frappe.throw(_("ساختار ریشه تیم فروش تعریف نشده است."))
	frappe.get_doc({
		"doctype": "CRM Sales Hierarchy",
		"full_name": f"{vertical or 'All'} - {user.full_name}",
		"user": email,
		"reports_to": parent,
		"is_group": 1 if team_role == "ادمین کل" or team_role in MANAGER_TEAM_ROLES else 0,
	}).insert(ignore_permissions=True)
	return {"user": email, "full_name": user.full_name, "message": "کاربر با نقش و ساختار تیمی ثبت شد."}


@frappe.whitelist(methods=["POST"])
def update_operational_user(email: str, first_name: str, last_name: str = "", password: str = "", team_role: str = "کارشناس جذب", vertical: str = "", manager: str = "", enabled: int = 1):
	"""Update login, CRM roles and hierarchy atomically from the controlled admin form."""
	_require_user_admin()
	email = (email or "").strip().lower()
	first_name = (first_name or "").strip()
	last_name = (last_name or "").strip()
	password = password or ""
	team_role = (team_role or "").strip()
	vertical = (vertical or "").strip()
	manager = (manager or "").strip().lower()
	enabled = 1 if str(enabled).lower() in {"1", "true", "yes"} else 0
	if email == "administrator" or not frappe.db.exists("User", email):
		frappe.throw(_("کاربر انتخاب‌شده معتبر نیست."))
	if not first_name or len(first_name) > 80 or len(last_name) > 80:
		frappe.throw(_("نام معتبر وارد کنید."))
	if team_role not in USER_ADMIN_ROLES:
		frappe.throw(_("نقش انتخاب‌شده معتبر نیست."))
	if password and len(password) < 12:
		frappe.throw(_("رمز جدید باید حداقل ۱۲ کاراکتر باشد."))
	if team_role != "ادمین کل" and vertical not in USER_TEAM_CODES:
		frappe.throw(_("تیم سازمانی معتبر را انتخاب کنید."))
	if team_role in {PLATFORM_MANAGER_ROLE, PLATFORM_SPECIALIST_ROLE} and vertical != PLATFORM_TEAM:
		frappe.throw(_("نقش پلتفرم فقط در تیم پلتفرم قابل استفاده است."))
	if team_role in {"مدیر ورتیکال", "کارشناس جذب"} and vertical == PLATFORM_TEAM:
		frappe.throw(_("برای تیم پلتفرم، نقش پلتفرم را انتخاب کنید."))
	if team_role in SPECIALIST_TEAM_ROLES:
		manager_row = frappe.db.get_value("User", manager, ["enabled", "custom_team_role_fa", "custom_owning_vertical"], as_dict=True)
		expected_manager_role = PLATFORM_MANAGER_ROLE if team_role == PLATFORM_SPECIALIST_ROLE else "مدیر ورتیکال"
		if not manager_row or not manager_row.enabled or manager_row.custom_team_role_fa != expected_manager_role:
			frappe.throw(_("مدیر مستقیم انتخاب‌شده معتبر یا فعال نیست."))
		if manager_row.custom_owning_vertical != vertical:
			frappe.throw(_("مدیر مستقیم و کارشناس باید در یک ورتیکال باشند."))
	else:
		manager = "Administrator"

	node_name = frappe.db.get_value("CRM Sales Hierarchy", {"user": email}, "name")
	if node_name:
		direct_reports = frappe.db.count("CRM Sales Hierarchy", {"reports_to": node_name})
		if direct_reports and (team_role in SPECIALIST_TEAM_ROLES or not enabled):
			frappe.throw(_("این کاربر زیرمجموعه فعال دارد. ابتدا اعضای تیم او را به مدیر دیگری منتقل کنید."))

	profile = "مدیر ورتیکال" if team_role == "ادمین کل" or team_role in MANAGER_TEAM_ROLES else "کارشناس جذب"
	user = frappe.get_doc("User", email)
	user.remove_roles("System Manager", "Sales Manager", "Vertical Manager", "Sales User")
	user.first_name = first_name
	user.last_name = last_name
	user.enabled = enabled
	user.language = "fa"
	user.role_profile_name = profile
	user.custom_owning_vertical = "" if team_role == "ادمین کل" else vertical
	user.custom_team_role_fa = team_role
	user.custom_team_manager = manager
	user.save(ignore_permissions=True)
	if team_role == "ادمین کل":
		user.add_roles("System Manager", "Sales Manager", "Vertical Manager")
	if password:
		update_password(email, password)

	root = frappe.db.get_value("CRM Sales Hierarchy", {"user": "Administrator"}, "name")
	parent = frappe.db.get_value("CRM Sales Hierarchy", {"user": manager}, "name") or root
	if not parent:
		frappe.throw(_("ساختار ریشه تیم فروش تعریف نشده است."))
	if node_name:
		node = frappe.get_doc("CRM Sales Hierarchy", node_name)
		node.full_name = f"{vertical or 'All'} - {user.full_name}"
		node.reports_to = parent
		node.is_group = 1 if team_role == "ادمین کل" or team_role in MANAGER_TEAM_ROLES else 0
		node.save(ignore_permissions=True)
	else:
		frappe.get_doc({"doctype": "CRM Sales Hierarchy", "full_name": f"{vertical or 'All'} - {user.full_name}", "user": email, "reports_to": parent, "is_group": 1 if team_role == "ادمین کل" or team_role in MANAGER_TEAM_ROLES else 0}).insert(ignore_permissions=True)
	return {"user": email, "full_name": user.full_name, "message": "اطلاعات و دسترسی‌های کاربر به‌روزرسانی شد."}


@lru_cache(maxsize=1)
def _taxonomy_by_category():
	path = Path(__file__).with_name("leadops_taxonomy.json")
	return {row["category_fa"]: row for row in json.loads(path.read_text(encoding="utf-8"))["categories"]}


@lru_cache(maxsize=1)
def _taxonomy_rows():
	return list(_taxonomy_by_category().values())


def _manager_for_vertical(vertical):
	manager = VERTICAL_MANAGERS.get(vertical)
	if not manager or not frappe.db.get_value("User", manager, "enabled"):
		frappe.throw(_("برای ورتیکال انتخاب‌شده مدیر فعال تعریف نشده است."))
	return manager


def _operational_user(user):
	return bool(
		user
		and user not in {"Administrator", "leadops-integration@snapp-pay.local", "ali.fadaei@snapppay.ir"}
		and frappe.db.get_value("User", user, "enabled")
		and set(frappe.get_roles(user)).intersection(CRM_ALLOWED_ROLES)
	)


def _validate_assignment_mapping(owner, vertical):
	"""Allow any operator to assign, while rejecting inconsistent target mappings."""
	if not _operational_user(owner):
		frappe.throw(_("مسئول پیگیری باید یکی از کاربران عملیاتی فعال CRM باشد."))
	owner_vertical = (frappe.db.get_value("User", owner, "custom_owning_vertical") or "").strip()
	owner_role = (frappe.db.get_value("User", owner, "custom_team_role_fa") or "").strip()
	if owner == MASS_ACQUISITION_OWNER:
		return
	if owner_role in {PLATFORM_MANAGER_ROLE, PLATFORM_SPECIALIST_ROLE} and owner_vertical == PLATFORM_TEAM:
		return
	if not owner_vertical or owner_vertical != vertical:
		frappe.throw(_("کارشناس انتخاب‌شده عضو ورتیکال این کتگوری نیست. ابتدا کتگوری درست را انتخاب کنید یا کارشناس همان ورتیکال را برگزینید."))


def validate_lead_taxonomy(doc, method=None):
	"""Validate human inputs and keep the taxonomy as one atomic choice."""
	# Normalize legacy collector values before validating any user operation.
	# This prevents an unrelated manager decision from failing on old data.
	for fieldname, aliases in LEGACY_CONTROLLED_VALUES.items():
		if doc.get(fieldname) in aliases:
			setattr(doc, fieldname, aliases[doc.get(fieldname)])
	# Older verification runs stored diagnostic strings such as ``HTTP 418``
	# or provider-specific messages in fields that are controlled choices now.
	# An unrelated manager decision must not fail because of that historical
	# value. Normalize only values already stored in the database; a new invalid
	# human input is still rejected below.
	controlled_fields = {
		"custom_website_state": WEBSITE_STATES,
		"custom_checkout_status": CHECKOUT_STATES,
		"custom_enamad_status": ENAMAD_STATES,
		"custom_purchase_flow_stage": PURCHASE_STAGES,
		"custom_network_access_status": NETWORK_STATES,
	}
	if not doc.is_new():
		for fieldname, allowed in controlled_fields.items():
			value = (doc.get(fieldname) or "").strip()
			if value and value not in allowed:
				stored = (frappe.db.get_value("CRM Lead", doc.name, fieldname) or "").strip()
				if stored == value:
					setattr(doc, fieldname, "نامشخص")
	website = (doc.get("website") or "").strip()
	if website:
		parsed = urlparse(website if "://" in website else f"https://{website}")
		host = (parsed.hostname or "").lower().strip(".")
		if not host or "." not in host or not re.fullmatch(r"[a-z0-9.-]+", host):
			frappe.throw(_("آدرس وب‌سایت معتبر نیست؛ دامنه یا آدرس کامل سایت را وارد کنید."))
	email = (doc.get("email") or "").strip()
	if email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
		frappe.throw(_("فرمت ایمیل معتبر نیست."))
	phone = (doc.get("mobile_no") or "").strip()
	if phone:
		digits = re.sub(r"\D", "", phone)
		if not 10 <= len(digits) <= 13:
			frappe.throw(_("شماره تماس باید بین ۱۰ تا ۱۳ رقم داشته باشد."))
	for fieldname, label, limit in (
		("organization", "نام کسب‌وکار", 180), ("custom_province", "استان", 80),
		("custom_city", "شهر", 80), ("custom_contact_address", "آدرس", 500),
	):
		if len((doc.get(fieldname) or "").strip()) > limit:
			frappe.throw(_(f"{label} بیش از حد طولانی است."))
	if not doc.is_new() and doc.has_value_changed("website"):
		doc.custom_intake_requested = 1
		doc.custom_intake_result = "آدرس سایت تغییر کرد؛ تطبیق با بانک لید در حال انجام است."
	for fieldname in ("custom_priority_score", "custom_data_quality_score", "custom_taxonomy_confidence", "custom_seo_score", "custom_traffic_score", "custom_sales_score", "custom_purchase_flow_score"):
		value = doc.get(fieldname)
		if value not in (None, "") and not 0 <= float(value) <= 100:
			frappe.throw(_("امتیازها باید بین ۰ تا ۱۰۰ باشند."))
	for fieldname in ("custom_internal_link_count", "custom_product_link_count", "custom_sitemap_url_count", "custom_price_signal_count", "custom_response_ms"):
		value = doc.get(fieldname)
		if value not in (None, "") and float(value) < 0:
			frappe.throw(_("شمارنده‌ها و زمان پاسخ نمی‌توانند منفی باشند."))
	for fieldname, allowed, label in (
		("custom_website_state", WEBSITE_STATES, "وضعیت پاسخ سایت"),
		("custom_checkout_status", CHECKOUT_STATES, "وضعیت فروش آنلاین"),
		("custom_enamad_status", ENAMAD_STATES, "وضعیت اعتبار اینماد"),
		("custom_purchase_flow_stage", PURCHASE_STAGES, "آخرین مرحله خرید"),
		("custom_network_access_status", NETWORK_STATES, "وضعیت دسترسی شبکه"),
	):
		if (doc.is_new() or doc.has_value_changed(fieldname)) and doc.get(fieldname) not in (None, "") and doc.get(fieldname) not in allowed:
			frappe.throw(_(f"{label} باید از گزینه‌های استاندارد انتخاب شود."))

	owner_changed = not doc.is_new() and doc.has_value_changed("lead_owner")
	taxonomy_changed = not doc.is_new() and any(doc.has_value_changed(fieldname) for fieldname in (
		"custom_category_fa", "custom_super_category_fa", "custom_owning_vertical",
	))
	if owner_changed and not doc.flags.get("leadops_assignment_authorized") and frappe.session.user != "leadops-integration@snapp-pay.local":
		frappe.throw(_("مسئول پیگیری فقط از فرم کنترل‌شده «تغییر مسئول» یا «تأیید و اساین» قابل تغییر است."), frappe.PermissionError)
	if taxonomy_changed and not doc.flags.get("leadops_taxonomy_authorized") and frappe.session.user != "leadops-integration@snapp-pay.local":
		frappe.throw(_("ورتیکال و کتگوری فقط از فرم کنترل‌شده «انتقال به مسیر درست» قابل تغییر هستند."), frappe.PermissionError)

	if doc.get("lead_owner") and (doc.is_new() or owner_changed):
		owner = doc.lead_owner
		if not frappe.db.get_value("User", owner, "enabled") or not set(frappe.get_roles(owner)).intersection(CRM_ALLOWED_ROLES):
			frappe.throw(_("مسئول پیگیری باید یکی از کاربران فعال CRM باشد."))

	category = (doc.get("custom_category_fa") or "").strip()
	vertical = (doc.get("custom_owning_vertical") or "").strip()
	super_category = (doc.get("custom_super_category_fa") or "").strip()
	category_changed = doc.is_new() or doc.has_value_changed("custom_category_fa")
	vertical_changed = not doc.is_new() and doc.has_value_changed("custom_owning_vertical")
	super_changed = not doc.is_new() and doc.has_value_changed("custom_super_category_fa")

	if category_changed and category:
		item = _taxonomy_by_category().get(category)
		if not item:
			frappe.throw(_("کتگوری انتخاب‌شده در تکسونومی مصوب وجود ندارد."))
		doc.custom_category_fa = item["category_fa"]
		doc.custom_super_category_fa = item["super_category_fa"]
		doc.custom_owning_vertical = item["owning_vertical"]
		if not doc.is_new() and not doc.flags.get("leadops_preserve_owner"):
			# A category correction is a route transfer, not a partial text edit.
			doc.lead_owner = _manager_for_vertical(item["owning_vertical"])
			doc.status = "در انتظار بررسی مدیر"
			doc.custom_manager_decision = "در انتظار تصمیم"
	elif vertical_changed:
		valid_verticals = {row["owning_vertical"] for row in _taxonomy_rows()}
		if vertical and vertical not in valid_verticals:
			frappe.throw(_("ورتیکال انتخاب‌شده در تکسونومی مصوب وجود ندارد."))
		if category and _taxonomy_by_category().get(category, {}).get("owning_vertical") != vertical:
			doc.custom_category_fa = ""
		if super_category and not any(row["owning_vertical"] == vertical and row["super_category_fa"] == super_category for row in _taxonomy_rows()):
			doc.custom_super_category_fa = ""
	elif super_changed:
		matching = [row for row in _taxonomy_rows() if row["super_category_fa"] == super_category]
		if super_category and not matching:
			frappe.throw(_("گروه اصلی انتخاب‌شده در تکسونومی مصوب وجود ندارد."))
		if category and _taxonomy_by_category().get(category, {}).get("super_category_fa") != super_category:
			doc.custom_category_fa = ""
		verticals = {row["owning_vertical"] for row in matching}
		if len(verticals) == 1:
			doc.custom_owning_vertical = next(iter(verticals))
	elif category:
		item = _taxonomy_by_category().get(category)
		if not item:
			frappe.throw(_("کتگوری انتخاب‌شده در تکسونومی مصوب وجود ندارد."))

	# Interactive owner changes must remain compatible with the final taxonomy.
	# Integration refreshes do not alter lead_owner and therefore are unaffected.
	if doc.get("lead_owner") and (doc.is_new() or doc.has_value_changed("lead_owner")) and doc.get("custom_owning_vertical"):
		_validate_assignment_mapping(doc.lead_owner, doc.custom_owning_vertical)


def sync_lead_owner_assignment(doc, method=None):
	"""Keep operational queues and assignment records aligned after every save."""
	# Dashboard cards and their destination lists must change in the same
	# transaction as the lead.  The five-minute scheduler remains only as a
	# reconciliation safety net for time passing and direct database updates.
	_refresh_followup_overdue_flag(doc.name)
	if doc.is_new() or not doc.has_value_changed("lead_owner"):
		return
	new_owner = (doc.get("lead_owner") or "").strip()
	open_todos = frappe.get_all(
		"ToDo",
		filters={"reference_type": "CRM Lead", "reference_name": doc.name, "status": "Open"},
		fields=["name", "allocated_to"],
	)
	for todo in open_todos:
		if todo.allocated_to != new_owner:
			frappe.db.set_value("ToDo", todo.name, "status", "Cancelled", update_modified=False)
	if new_owner and not any(todo.allocated_to == new_owner for todo in open_todos):
		from frappe.desk.form.assign_to import _add
		_add({
			"doctype": "CRM Lead",
			"name": doc.name,
			"assign_to": [new_owner],
			"description": "مسئول پیگیری توسط کاربر تغییر کرد.",
		}, ignore_permissions=True)


def prevent_lead_deletion(doc, method=None):
	"""Leads are audit records and cannot be deleted through Frappe or its API."""
	frappe.throw(_("حذف لید مجاز نیست. برای توقف پیگیری، اقدام مناسب را روی لید ثبت کنید."), frappe.PermissionError)


def _selected_values(value):
	if isinstance(value, str):
		try:
			parsed = frappe.parse_json(value)
			if isinstance(parsed, list):
				return list(dict.fromkeys(str(x).strip() for x in parsed if str(x).strip()))
		except Exception:
			return [x.strip() for x in re.split(r"\s*[|,،\n]\s*", value) if x.strip()]
	return list(dict.fromkeys(str(x).strip() for x in (value or []) if str(x).strip()))


@frappe.whitelist(methods=["POST"])
def update_manual_evidence(lead: str, website_state: str, checkout_status: str, enamad_status: str,
		purchase_flow_stage: str, network_access_status: str, payment_gateways=None,
		purchase_flow_issues=None, note: str = ""):
	"""Store human-observable evidence using controlled values and an audit note."""
	doc = frappe.get_doc("CRM Lead", lead)
	_require_lead_access(doc)
	website_state = (website_state or "").strip()
	if website_state != "فعال":
		# Checkout, gateway and purchase evidence cannot be observed when the
		# website itself is unavailable. Store one explicit state instead of a
		# collection of misleading "not found" values.
		checkout_status = NOT_REVIEWABLE
		enamad_status = NOT_REVIEWABLE
		purchase_flow_stage = NOT_REVIEWABLE
		payment_gateways = []
		purchase_flow_issues = ["سایت در دسترس نیست"]
	values = {
		"custom_website_state": (website_state, WEBSITE_STATES),
		"custom_checkout_status": ((checkout_status or "").strip(), CHECKOUT_STATES),
		"custom_enamad_status": ((enamad_status or "").strip(), ENAMAD_STATES),
		"custom_purchase_flow_stage": ((purchase_flow_stage or "").strip(), PURCHASE_STAGES),
		"custom_network_access_status": ((network_access_status or "").strip(), NETWORK_STATES),
	}
	for fieldname, (value, allowed) in values.items():
		if value not in allowed:
			frappe.throw(_("همه شواهد تک‌گزینه‌ای را از فهرست استاندارد انتخاب کنید."))
		setattr(doc, fieldname, value)
	gateways = _selected_values(payment_gateways)
	issues = _selected_values(purchase_flow_issues)
	if set(gateways) - PAYMENT_GATEWAYS:
		frappe.throw(_("یکی از درگاه‌های انتخاب‌شده معتبر نیست."))
	if not issues or set(issues) - PURCHASE_ISSUES:
		frappe.throw(_("حداقل یک وضعیت معتبر برای تجربه خرید انتخاب کنید."))
	if "مشکل خاصی مشاهده نشد" in issues and len(issues) > 1:
		frappe.throw(_("«مشکل خاصی مشاهده نشد» را نمی‌توان همراه مشکل دیگری انتخاب کرد."))
	doc.custom_payment_gateways = " | ".join(gateways)
	doc.custom_purchase_flow_issues = " | ".join(issues)
	doc.save()
	summary = f"بررسی دستی شواهد: سایت {website_state}، فروش آنلاین {checkout_status}، اینماد {enamad_status}، مرحله خرید {purchase_flow_stage}"
	if gateways:
		summary += "، درگاه‌ها: " + "، ".join(gateways)
	summary += "، تجربه خرید: " + "، ".join(issues)
	if (note or "").strip():
		summary += " | توضیح: " + note.strip()
	doc.add_comment("Info", summary)
	frappe.db.commit()
	return {"lead": doc.name, "message": "شواهد بررسی دستی ذخیره و در تاریخچه ثبت شد."}


def _recheck_manager_for(user: str, vertical: str):
	"""Return the manager who supervises a technical hold without owning the lead."""
	row = frappe.db.get_value(
		"User", user,
		["custom_team_role_fa", "custom_team_manager", "enabled"], as_dict=True,
	) or {}
	if row.get("custom_team_role_fa") in SPECIALIST_TEAM_ROLES:
		manager = (row.get("custom_team_manager") or "").strip()
		if manager and frappe.db.get_value("User", manager, "enabled"):
			return manager
	if row.get("custom_team_role_fa") in MANAGER_TEAM_ROLES and row.get("enabled"):
		return user
	return _manager_for_vertical(vertical)


@frappe.whitelist(methods=["POST"])
def request_lead_recheck(lead: str, reason: str, note: str = ""):
	"""Manager-only technical hold; specialists use the manager-rejection form."""
	doc = frappe.get_doc("CRM Lead", lead)
	_require_lead_access(doc)
	_require_manager_for_direct_recheck()
	reason = (reason or "").strip()
	scope = RECHECK_REASON_SCOPES.get(reason)
	if not scope:
		frappe.throw(_("دلیل بررسی مجدد را از فهرست استاندارد انتخاب کنید."))
	roles = set(frappe.get_roles())
	is_manager = bool(roles.intersection({"System Manager", "Sales Manager"})) or frappe.session.user == "Administrator"
	if not is_manager and doc.lead_owner != frappe.session.user:
		frappe.throw(_("فقط مسئول فعلی لید یا مدیر می‌تواند آن را برای بررسی مجدد ارسال کند."), frappe.PermissionError)

	current_owner = doc.lead_owner
	review_manager = _recheck_manager_for(frappe.session.user, doc.custom_owning_vertical)
	doc.flags.leadops_preserve_owner = True
	doc.status = "نیازمند بررسی مجدد سایت" if scope == "validation" else "نیازمند تکمیل مجدد اطلاعات"
	doc.custom_manager_decision = "بازگشت برای بررسی خودکار"
	doc.custom_manager_reason = reason
	doc.custom_manager_return_reason = reason
	doc.custom_manager_review_note = (note or "").strip()
	doc.save(ignore_permissions=True)

	for task_name in frappe.get_all(
		"CRM Task",
		filters={"reference_doctype": "CRM Lead", "reference_docname": doc.name, "status": ["not in", ["Done", "Canceled"]]},
		pluck="name",
	):
		frappe.db.set_value("CRM Task", task_name, "status", "Canceled")
	doc.add_comment(
		"Info",
		f"درخواست بررسی مجدد توسط {frappe.session.user}: {reason} | صف: {'اعتبارسنجی سایت' if scope == 'validation' else 'وریفیکیشن اطلاعات'}"
		+ (f" | توضیح: {note.strip()}" if (note or "").strip() else "")
		+ (f" | مسئول فروش حفظ شد: {current_owner}" if current_owner else "")
		+ (f" | مدیر ناظر: {review_manager}" if review_manager else ""),
	)
	frappe.db.commit()
	return {
		"lead": doc.name,
		"status": doc.status,
		"owner": current_owner,
		"review_manager": review_manager,
		"scope": scope,
		"message": "پیگیری فروش موقتاً متوقف شد؛ مسئول فروش حفظ شد و بررسی فنی در صف مربوط قرار گرفت.",
	}


def get_session_role_flags():
	roles = set(frappe.get_roles())
	is_app_admin = frappe.session.user in CRM_ADMIN_USERS

	if not roles.intersection(set(CRM_ALLOWED_ROLES)):
		frappe.throw(_("You are not permitted to access CRM resources."), frappe.PermissionError)

	return {
		"is_system_manager": "System Manager" in roles or is_app_admin,
		"is_sales_manager": "Sales Manager" in roles and "System Manager" not in roles,
		"is_sales_user": "Sales User" in roles
		and "Sales Manager" not in roles
		and "System Manager" not in roles,
	}


USER_FIELDS = [
	"name",
	"email",
	"enabled",
	"user_image",
	"first_name",
	"last_name",
	"full_name",
	"user_type",
	"language",
	"custom_owning_vertical",
	"custom_team_role_fa",
	"custom_team_manager",
]


def get_allowed_team_users(user: str | None = None):
	"""Return the current user's own Sales Hierarchy subtree."""
	user = user or frappe.session.user
	roles = set(frappe.get_roles(user))
	if user == "Administrator" or user in CRM_ADMIN_USERS or "System Manager" in roles:
		return None
	node = frappe.db.get_value(
		"CRM Sales Hierarchy", {"user": user}, ["lft", "rgt"], as_dict=True
	)
	if not node:
		return [user]
	team = frappe.get_all(
		"CRM Sales Hierarchy",
		filters={"lft": [">=", node.lft], "rgt": ["<=", node.rgt]},
		pluck="user",
	)
	return list(dict.fromkeys([x for x in team if x])) or [user]


@frappe.whitelist()
def get_users(include_all: bool = False):
	"""Return (users, crm_users) for the CRM frontend.

	By default (`include_all=False`) the User query is filtered at SQL level
	to just users with CRM roles — typically a handful of rows. This unblocks
	the UI on initial load even on sites with hundreds of thousands of users.

	When `include_all=True` and the session has System Manager, the full
	enabled user list is returned. The frontend uses this path for a
	non-blocking background fetch that populates name/avatar info for
	non-CRM users referenced in CRM activity. Non-System-Manager sessions
	cannot escalate by passing this param.
	"""
	session_roles = get_session_role_flags()

	# Param arrives as a string from the HTTP layer; coerce.
	if isinstance(include_all, str):
		include_all = include_all.lower() in ("1", "true", "yes")
	if not session_roles["is_system_manager"]:
		include_all = False

	# Always need the CRM user name set — used both as the filter for the
	# fast path and as the membership check on the full path.
	crm_user_names = set(
		frappe.get_all(
			"Has Role",
			filters={"parenttype": "User", "role": ["in", CRM_ALLOWED_ROLES]},
			pluck="parent",
			distinct=True,
		)
	)
	crm_user_names.add("Administrator")
	user_filters = {"enabled": 1}
	if not include_all:
		user_filters["name"] = ["in", list(crm_user_names)]

	users = frappe.qb.get_query(
		"User",
		fields=USER_FIELDS,
		order_by="full_name asc",
		filters=user_filters,
	).run(as_dict=1)

	if not users:
		return [], []

	system_language = frappe.db.get_single_value("System Settings", "language")
	session_user = frappe.session.user

	# Has Role lookup — restrict by parent on the fast path (tiny IN list);
	# unfiltered scan on the full path because the IN list would otherwise
	# carry every enabled user name (see commit dropping IN-list filters).
	if include_all:
		role_filters = {"parenttype": "User"}
	else:
		role_filters = {"parenttype": "User", "parent": ["in", list(crm_user_names)]}
	role_rows = frappe.get_all("Has Role", filters=role_filters, fields=["parent", "role"])
	roles_by_user = {}
	for row in role_rows:
		roles_by_user.setdefault(row.parent, []).append(row.role)

	# Telephony agent table is tiny on any real site; full pluck is cheaper
	# than serializing an IN list and gives identical results.
	telephony_agents = set(frappe.get_all("CRM Telephony Agent", pluck="user"))

	role_priority = ("System Manager", "Sales Manager", "Sales User", "Guest")
	crm_users = []

	for user in users:
		if session_user == user.name:
			user.session_user = True

		# Administrator has every role implicitly via frappe.get_roles() but
		# its Has Role child table is not guaranteed to contain System Manager
		# on every install — special-case it to avoid locking the admin out.
		if user.name == "Administrator":
			user.roles = ["System Manager", "All"]
			user.role = "System Manager"
		else:
			# Mirror frappe.get_roles() which appends implicit "All" and "Guest"
			user.roles = [*roles_by_user.get(user.name, []), "All", "Guest"]
			user.role = ""
			for role in role_priority:
				if role in user.roles:
					user.role = role
					break

		user.is_telephony_agent = user.name in telephony_agents
		user.language = user.language or system_language

		if user.role in CRM_ALLOWED_ROLES:
			crm_users.append(user)

	if not include_all:
		# Fast path — both positions are the CRM users.
		return crm_users, crm_users

	return users, crm_users


@frappe.whitelist()
def get_user_info(users: str | list):
	"""Resolve display info for a batch of User names.

	Used by the frontend to fill in name/avatar info for non-CRM users
	referenced in CRM activity (comment authors, doc owners, etc.) when
	the background full-list fetch has not yet landed. Gated behind a
	CRM role; capped at 200 names per call to limit enumeration cost.
	"""
	get_session_role_flags()

	if isinstance(users, str):
		users = frappe.parse_json(users)
	if not users:
		return []

	return frappe.get_all(
		"User",
		filters={"name": ["in", list(users)[:200]]},
		fields=["name", "email", "full_name", "user_image", "user_type"],
	)


@frappe.whitelist()
def get_lead_form_options():
	"""One source for the add, transfer and assignment forms."""
	get_session_role_flags()
	categories = []
	for row in sorted(_taxonomy_rows(), key=lambda x: (x["owning_vertical"], x["super_category_fa"], x["category_fa"])):
		categories.append({
			"category": row["category_fa"],
			"super_category": row["super_category_fa"],
			"vertical": row["owning_vertical"],
			"manager": VERTICAL_MANAGERS.get(row["owning_vertical"], ""),
		})
	users = frappe.get_all(
		"User", filters={"enabled": 1},
		fields=["name", "full_name", "custom_owning_vertical", "custom_team_role_fa"],
		order_by="full_name asc",
	)
	users = [u for u in users if _operational_user(u.name)]
	caller = frappe.db.get_value(
		"User", frappe.session.user,
		["custom_team_role_fa", "custom_owning_vertical"], as_dict=True,
	) or {}
	if caller.get("custom_team_role_fa") == PLATFORM_MANAGER_ROLE:
		users = [
			u for u in users
			if u.custom_team_role_fa == PLATFORM_SPECIALIST_ROLE
			and u.custom_owning_vertical == PLATFORM_TEAM
			and frappe.db.get_value("User", u.name, "custom_team_manager") == frappe.session.user
		]
	return {
		"categories": categories,
		"users": users,
		"manager_action_reasons": {key: sorted(values) for key, values in MANAGER_ACTION_REASONS.items()},
		"negotiation_results": sorted(NEGOTIATION_RESULTS),
		"sales_rejection_reasons": sorted(SALES_REJECTION_REASONS),
		"sales_actions_by_status": {key: sorted(values, key=lambda value: SALES_ACTION_ORDER.get(value, 999)) for key, values in SALES_ACTIONS_BY_STATUS.items()},
		"sales_results_by_action": {key: list(SALES_RESULT_ORDER.get(key, sorted(values))) for key, values in SALES_RESULTS_BY_ACTION.items()},
	}


def _canonical_website(value):
	value = (value or "").strip()
	parsed = urlparse(value if "://" in value else f"https://{value}")
	host = (parsed.hostname or "").lower().strip(".")
	if not host or "." not in host or not re.fullmatch(r"[a-z0-9.-]+", host):
		frappe.throw(_("آدرس وب‌سایت معتبر نیست."))
	if host.startswith("www."):
		host = host[4:]
	return f"https://{host}"


@frappe.whitelist(methods=["POST"])
def create_manual_lead(organization: str, website: str, category: str, mobile_no: str = "",
		email: str = "", province: str = "", city: str = "", address: str = "", note: str = ""):
	"""Create a correctly-routed lead from the compact operational form."""
	get_session_role_flags()
	organization = (organization or "").strip()
	if not organization:
		frappe.throw(_("نام کسب‌وکار الزامی است."))
	item = _taxonomy_by_category().get((category or "").strip())
	if not item:
		frappe.throw(_("کتگوری را از فهرست مصوب انتخاب کنید."))
	website = _canonical_website(website)
	host = urlparse(website).hostname
	variants = [website, f"http://{host}", f"https://www.{host}", f"http://www.{host}"]
	existing = frappe.get_all("CRM Lead", filters={"website": ["in", variants]}, pluck="name", limit=1)
	if existing:
		return {"name": existing[0], "created": False, "message": "این وب‌سایت قبلاً ثبت شده است؛ رکورد موجود باز شد."}
	manager = _manager_for_vertical(item["owning_vertical"])
	doc = frappe.get_doc({
		"doctype": "CRM Lead",
		"first_name": organization,
		"organization": organization,
		"website": website,
		"mobile_no": (mobile_no or "").strip(),
		"email": (email or "").strip(),
		"custom_province": (province or "").strip(),
		"custom_city": (city or "").strip(),
		"custom_contact_address": (address or "").strip(),
		"custom_category_fa": item["category_fa"],
		"custom_super_category_fa": item["super_category_fa"],
		"custom_owning_vertical": item["owning_vertical"],
		"lead_owner": manager,
		"status": "در انتظار بررسی مدیر",
		"custom_manager_decision": "در انتظار تصمیم",
		"custom_intake_requested": 1,
		"custom_intake_result": "در صف تطبیق و تکمیل از بانک لید",
	})
	# The target owner may belong to another vertical. The endpoint has already
	# validated the caller, taxonomy and target user, so Frappe's generic User
	# link permission must not block the routed insert.
	doc.insert(ignore_permissions=True)
	if (note or "").strip():
		doc.add_comment("Info", "توضیح ثبت‌کننده: " + note.strip())
	frappe.db.commit()
	return {"name": doc.name, "created": True, "message": "لید ثبت شد و برای بررسی به مدیر ورتیکال درست ارجاع شد."}


@frappe.whitelist(methods=["POST"])
def transfer_lead_taxonomy(lead: str, category: str, note: str = ""):
	"""Atomically change category, vertical and destination manager."""
	_require_manager()
	doc = frappe.get_doc("CRM Lead", lead)
	_require_lead_access(doc)
	item = _taxonomy_by_category().get((category or "").strip())
	if not item:
		frappe.throw(_("کتگوری را از فهرست مصوب انتخاب کنید."))
	old = (doc.custom_category_fa, doc.custom_owning_vertical, doc.lead_owner)
	manager = _manager_for_vertical(item["owning_vertical"])
	doc.custom_category_fa = item["category_fa"]
	doc.custom_super_category_fa = item["super_category_fa"]
	doc.custom_owning_vertical = item["owning_vertical"]
	doc.lead_owner = manager
	doc.flags.leadops_taxonomy_authorized = True
	doc.flags.leadops_assignment_authorized = True
	doc.status = "در انتظار بررسی مدیر"
	doc.custom_manager_decision = "در انتظار تصمیم"
	doc.custom_manager_reason = ""
	doc.custom_manager_review_note = (note or "").strip()
	doc.save(ignore_permissions=True)
	doc.add_comment("Info", f"اصلاح مسیر لید: {old[0] or 'بدون کتگوری'} / {old[1] or 'بدون ورتیکال'} / {old[2] or 'بدون مسئول'} ← {item['category_fa']} / {item['owning_vertical']} / {manager}" + (f" | توضیح: {note.strip()}" if note.strip() else ""))
	frappe.db.commit()
	return {"lead": doc.name, "manager": manager, "vertical": item["owning_vertical"], "message": "کتگوری، ورتیکال و مدیر ورتیکال هم‌زمان اصلاح شدند."}


@frappe.whitelist(methods=["POST"])
def assign_within_team(doctype: str, name: str, assign_to: str | list, category: str = ""):
	"""Assign to any operator and atomically keep taxonomy compatible."""
	assignees = frappe.parse_json(assign_to) if isinstance(assign_to, str) else assign_to
	assignees = list(dict.fromkeys(assignees or []))
	if doctype != "CRM Lead" or len(assignees) != 1:
		frappe.throw(_("یک مسئول پیگیری معتبر انتخاب کنید."))
	doc = frappe.get_doc(doctype, name)
	_require_lead_access(doc)
	if doc.status in {"در انتظار بررسی مدیر", "آماده تخصیص"}:
		frappe.throw(_("تخصیص اولیه فقط از فرم «بررسی و تعیین مسیر» و اقدام «تأیید و اساین» انجام می‌شود."))
	if doc.status in {"نیازمند بررسی مجدد سایت", "نیازمند تکمیل مجدد اطلاعات"}:
		frappe.throw(_("این لید در توقف فنی است؛ مسئول فعلی تا پایان بررسی حفظ می‌شود."))
	if doc.status in {"مختومه بدون جذب", "اضافه شدن به جذب انبوه", "قبلاً فعال شده — عدم پیگیری", "نمایش در اپلیکیشن"}:
		frappe.throw(_("در مرحله نهایی فعلی امکان تغییر مسئول پیگیری وجود ندارد."))
	old_vertical = doc.custom_owning_vertical
	assignee = assignees[0]
	if not _operational_user(assignee):
		frappe.throw(_("مسئول پیگیری باید یکی از کاربران عملیاتی فعال CRM باشد."))
	caller_role = frappe.db.get_value("User", frappe.session.user, "custom_team_role_fa")
	target = frappe.db.get_value("User", assignee, ["custom_owning_vertical", "custom_team_role_fa", "custom_team_manager"], as_dict=True) or {}
	target_vertical = (target.get("custom_owning_vertical") or "").strip()
	if caller_role == PLATFORM_MANAGER_ROLE and not (
		target.get("custom_team_role_fa") == PLATFORM_SPECIALIST_ROLE
		and target_vertical == PLATFORM_TEAM
		and target.get("custom_team_manager") == frappe.session.user
	):
		frappe.throw(_("مدیر پلتفرم فقط می‌تواند لید را به کارشناسان پلتفرم زیرمجموعه خودش اساین کند."))
	if assignee != MASS_ACQUISITION_OWNER and target_vertical != PLATFORM_TEAM and target_vertical != doc.custom_owning_vertical:
		item = _taxonomy_by_category().get((category or "").strip())
		if not item or item["owning_vertical"] != target_vertical:
			frappe.throw(_("برای اساین به کاربر ورتیکال دیگر، کتگوری درست همان ورتیکال را انتخاب کنید."))
		doc.custom_category_fa = item["category_fa"]
		doc.custom_super_category_fa = item["super_category_fa"]
		doc.custom_owning_vertical = item["owning_vertical"]
		doc.flags.leadops_taxonomy_authorized = True
	doc.lead_owner = assignee
	doc.flags.leadops_preserve_owner = True
	doc.flags.leadops_assignment_authorized = True
	if doc.status == "آماده تخصیص":
		doc.status = "تخصیص داده شده"
	doc.save(ignore_permissions=True)
	doc.add_comment("Info", f"مسئول پیگیری به {assignee} تغییر کرد." + (f" دسته‌بندی نیز به {doc.custom_category_fa} / {doc.custom_owning_vertical} منتقل شد." if target_vertical and target_vertical != PLATFORM_TEAM and target_vertical != old_vertical else ""))
	frappe.db.commit()
	return {"lead": doc.name, "owner": assignee, "vertical": doc.custom_owning_vertical, "message": "مسئول پیگیری و مسیر سازمانی لید با هم به‌روز شدند."}


MANAGER_ACTION_REASONS = {
	"تأیید و اساین": set(),
	"بازگشت برای بررسی خودکار": {
		*RECHECK_REASON_SCOPES,
	},
	"رد از فروش مستقیم": {
		"قبلاً برای قرارداد اقدام شده و احتمال موفقیت پایین است",
		"قبلاً قرارداد فعال دارد", "کسب‌وکار غیرفعال است",
		"رکورد تکراری است", "خارج از دامنه کسب‌وکارهای هدف است",
		"ریسک حقوقی یا اعتباری دارد", "سایر",
	},
	"اضافه شدن به جذب انبوه": {
		"ارزش فروش مستقیم پایین است", "مناسب جذب انبوه است", "سایر",
	},
}

FAILED_CONTACT_ACTION = "تماس ناموفق یا نیازمند پیگیری مجدد"
HISTORICAL_LEAD_ACTIONS = {"قبلاً فعال است", "قبلاً تأیید شده است", "قبلاً کنسل شده است"}
MANAGER_REFERRAL_ACTIONS = {*HISTORICAL_LEAD_ACTIONS, "ارسال پیشنهاد رد به مدیر"}

SALES_ACTIONS = {
	"قبلاً فعال است": {"status": "در انتظار بررسی مدیر", "touched": True},
	"قبلاً تأیید شده است": {"status": "در انتظار بررسی مدیر", "touched": True},
	"قبلاً کنسل شده است": {"status": "در انتظار بررسی مدیر", "touched": True},
	"ارسال پیشنهاد رد به مدیر": {"status": "در انتظار بررسی مدیر", "touched": True},
	FAILED_CONTACT_ACTION: {"status": "تلاش برای تماس", "touched": True},
	"تماس برقرار شد": {"status": "تماس اولیه انجام شد", "touched": True},
	"مذاکره انجام شد": {"status": "در حال مذاکره", "touched": True},
	"تأیید پیش‌نویس قرارداد": {"status": "پیش‌نویس قرارداد تأیید شد", "date": "custom_draft_approved_at"},
	"ارسال قرارداد": {"status": "قرارداد ارسال شد", "date": "custom_contract_sent_at"},
	"دریافت قرارداد امضا‌شده": {"status": "قرارداد امضا و دریافت شد", "date": "custom_contract_signed_at"},
	"شروع فعال‌سازی": {"status": "فعال‌سازی در حال انجام"},
	"تکمیل فعال‌سازی": {"status": "فعال‌سازی تکمیل شد", "date": "custom_activated_at"},
	"نمایش در اپلیکیشن": {"status": "نمایش در اپلیکیشن", "date": "custom_app_visible_at"},
}

SALES_ACTIONS_BY_STATUS = {
	"تخصیص داده شده": {*HISTORICAL_LEAD_ACTIONS, "ارسال پیشنهاد رد به مدیر", FAILED_CONTACT_ACTION, "تماس برقرار شد"},
	"تلاش برای تماس": {"قبلاً فعال است", "ارسال پیشنهاد رد به مدیر", FAILED_CONTACT_ACTION, "تماس برقرار شد"},
	"تماس اولیه انجام شد": {"قبلاً فعال است", "ارسال پیشنهاد رد به مدیر", "مذاکره انجام شد"},
	"در حال مذاکره": {"قبلاً فعال است", "ارسال پیشنهاد رد به مدیر", "مذاکره انجام شد", "تأیید پیش‌نویس قرارداد"},
	"در انتظار پیگیری": {"قبلاً فعال است", "ارسال پیشنهاد رد به مدیر", FAILED_CONTACT_ACTION, "تماس برقرار شد", "مذاکره انجام شد", "تأیید پیش‌نویس قرارداد"},
	"پیش‌نویس قرارداد تأیید شد": {"ارسال قرارداد"},
	"قرارداد ارسال شد": {"دریافت قرارداد امضا‌شده"},
	"قرارداد امضا و دریافت شد": {"شروع فعال‌سازی"},
	"فعال‌سازی در حال انجام": {"تکمیل فعال‌سازی"},
	"فعال‌سازی تکمیل شد": {"نمایش در اپلیکیشن"},
}
NEGOTIATION_RESULTS = {
	"بدون نتیجه", "پاسخ نداد", "نیازمند پیگیری", "علاقه مند",
	"نیازمند تصمیم گیری", "رد پیشنهاد", "قرارداد با رقیب",
	"شرایط تجاری نامناسب", "موفق", "قبلاً فعال است",
}
SALES_REJECTION_REASONS = {
	"آدرس سایت اشتباه یا غیرفعال است",
	"وضعیت اینماد اشتباه یا غیرفعال است",
	"تعداد محصولات ناکافی می‌باشد",
	"سبد خرید در سایت یافت نشد",
}
CONTACT_RESULTS = {
	"موفق",
	"علاقه‌مند به شرط قرارداد بهتر",
	"به دلیل همکاری با رقبا پیشنهاد همکاری رد شد",
	"با شرایط قرارداد فعلی مایل به همکاری نیستند",
	"امکان فروش اقساطی ندارند",
}
FAILED_CONTACT_RESULTS = {"بی‌پاسخ بار اول", "بی‌پاسخ بار دوم", "بی‌پاسخ بار سوم", "نیازمند پیگیری مجدد"}
# The Staging bootstrap derives its Select schema from these exact constants.
SALES_RESULTS_BY_ACTION = {
	"ارسال پیشنهاد رد به مدیر": SALES_REJECTION_REASONS,
	"تماس برقرار شد": CONTACT_RESULTS,
	FAILED_CONTACT_ACTION: FAILED_CONTACT_RESULTS,
	"مذاکره انجام شد": NEGOTIATION_RESULTS,
}
# Keep the requested action order in the UI instead of alphabetizing Persian text.
SALES_ACTION_ORDER = {name: index for index, name in enumerate((
	"ارسال پیشنهاد رد به مدیر", "تماس برقرار شد", FAILED_CONTACT_ACTION,
	"قبلاً فعال است", "قبلاً تأیید شده است", "قبلاً کنسل شده است", "مذاکره انجام شد",
	"تأیید پیش‌نویس قرارداد", "ارسال قرارداد", "دریافت قرارداد امضا‌شده",
	"شروع فعال‌سازی", "تکمیل فعال‌سازی", "نمایش در اپلیکیشن",
))}
SALES_RESULT_ORDER = {
	"ارسال پیشنهاد رد به مدیر": (
		"آدرس سایت اشتباه یا غیرفعال است", "وضعیت اینماد اشتباه یا غیرفعال است",
		"تعداد محصولات ناکافی می‌باشد", "سبد خرید در سایت یافت نشد",
	),
	"تماس برقرار شد": (
		"موفق", "علاقه‌مند به شرط قرارداد بهتر", "به دلیل همکاری با رقبا پیشنهاد همکاری رد شد",
		"با شرایط قرارداد فعلی مایل به همکاری نیستند", "امکان فروش اقساطی ندارند",
	),
	FAILED_CONTACT_ACTION: ("بی‌پاسخ بار اول", "بی‌پاسخ بار دوم", "بی‌پاسخ بار سوم", "نیازمند پیگیری مجدد"),
}

FOLLOWUP_OVERDUE_STATUSES = (
	"تلاش برای تماس", "تماس اولیه انجام شد", "در حال مذاکره", "در انتظار پیگیری",
	"پیش‌نویس قرارداد تأیید شد", "قرارداد ارسال شد",
)


def _refresh_followup_overdue_flag(lead: str):
	"""Recalculate one lead with database time, without firing another update."""
	frappe.db.sql("""UPDATE `tabCRM Lead`
		SET custom_followup_overdue = CASE
			WHEN custom_next_action_at IS NOT NULL AND custom_next_action_at < now()
			AND status IN %(statuses)s AND coalesce(custom_do_not_contact,0)=0 THEN 1 ELSE 0 END
		WHERE name=%(lead)s""", {
			"lead": lead,
			"statuses": tuple(FOLLOWUP_OVERDUE_STATUSES),
		})


def refresh_followup_overdue_flags():
	"""Refresh the indexed operational queue without touching modified timestamps."""
	statuses = tuple(FOLLOWUP_OVERDUE_STATUSES)
	frappe.db.sql("""UPDATE `tabCRM Lead`
		SET custom_followup_overdue = CASE
			WHEN custom_next_action_at IS NOT NULL AND custom_next_action_at < now()
			AND status IN %(statuses)s AND coalesce(custom_do_not_contact,0)=0 THEN 1 ELSE 0 END
		WHERE coalesce(custom_followup_overdue,0) <> CASE
			WHEN custom_next_action_at IS NOT NULL AND custom_next_action_at < now()
			AND status IN %(statuses)s AND coalesce(custom_do_not_contact,0)=0 THEN 1 ELSE 0 END""", {"statuses": statuses})
	frappe.db.commit()


def _require_manager():
	roles = set(frappe.get_roles())
	if frappe.session.user != "Administrator" and not roles.intersection({"System Manager", "Sales Manager"}):
		frappe.throw(_("Only a vertical manager can register this decision."), frappe.PermissionError)


def _require_lead_access(doc):
	roles = set(frappe.get_roles())
	if doc.get("custom_do_not_contact") and "System Manager" not in roles:
		frappe.throw(_("این لید قبلاً فعال شده و در جریان عملیاتی فروش نمایش داده نمی‌شود."), frappe.PermissionError)
	# Vertical managers may receive or transfer an exceptional lead from another
	# team. The default lists remain team-scoped, but a manager who opens such a
	# record must be able to correct its route or assign it through the validated
	# workflow instead of being blocked by the previous owner.
	if "Sales Manager" in roles:
		return
	allowed_team = get_allowed_team_users()
	if allowed_team is None or doc.lead_owner in allowed_team:
		return
	user_vertical = frappe.db.get_value("User", frappe.session.user, "custom_owning_vertical")
	if "Sales Manager" in roles and user_vertical and user_vertical == doc.custom_owning_vertical:
		return
	frappe.throw(_("You do not have access to this lead."), frappe.PermissionError)


def lead_permission_query_conditions(user=None):
	from crm.permissions.org_hierarchy import get_lead_permission_query_conditions
	user = user or frappe.session.user
	# The integration must find an existing lead by its immutable LeadOps id
	# before deciding between POST and PUT. Hiding records by human-team
	# hierarchy makes that lookup return an empty list and causes duplicate POSTs.
	if user == "leadops-integration@snapp-pay.local":
		return ""
	base = get_lead_permission_query_conditions(user)
	roles = set(frappe.get_roles(user))
	if user == "Administrator" or user in CRM_ADMIN_USERS or "System Manager" in roles:
		return ""
	exclusion = "coalesce(`tabCRM Lead`.`custom_do_not_contact`, 0) = 0"
	team_role = frappe.db.get_value("User", user, "custom_team_role_fa")
	if team_role == PLATFORM_MANAGER_ROLE or team_role in SPECIALIST_TEAM_ROLES:
		return exclusion
	if "Sales Manager" in roles:
		vertical = (frappe.db.get_value("User", user, "custom_owning_vertical") or "").strip()
		if vertical:
			return f"{exclusion} AND `tabCRM Lead`.`custom_owning_vertical` = {frappe.db.escape(vertical)}"
	return f"({base}) AND {exclusion}" if base else exclusion


def lead_has_permission(doc, ptype, user):
	from crm.permissions.org_hierarchy import has_lead_permission
	user = user or frappe.session.user
	# LeadOps is the only machine identity that creates and refreshes CRM leads.
	# Permit only the three operations required by sync. Destructive and workflow
	# permissions (delete, submit, cancel, share, etc.) stay denied.
	if user == "leadops-integration@snapp-pay.local":
		return ptype in {"read", "create", "write"}
	if user in CRM_ADMIN_USERS:
		return ptype not in {"delete", "cancel", "submit"}
	team_role = frappe.db.get_value("User", user, "custom_team_role_fa")
	if ptype == "read" and team_role in SPECIALIST_TEAM_ROLES and not doc.get("custom_do_not_contact"):
		return True
	if "Sales Manager" in set(frappe.get_roles(user)) and not doc.get("custom_do_not_contact"):
		return ptype in {"read", "write", "create", "share", "email", "print"}
	if user != "Administrator" and user not in CRM_ADMIN_USERS and "System Manager" not in set(frappe.get_roles(user)) and doc.get("custom_do_not_contact"):
		return False
	return has_lead_permission(doc, ptype, user)


@frappe.whitelist(methods=["POST"])
def register_manager_decision(lead: str, action: str, reason: str = "", note: str = "", owner: str = "", category: str = ""):
	"""Save one explicit manager decision; the LeadOps loop routes rechecks."""
	_require_manager()
	doc = frappe.get_doc("CRM Lead", lead)
	_require_lead_access(doc)
	action = (action or "").strip()
	reason = (reason or "").strip()
	if action not in MANAGER_ACTION_REASONS:
		frappe.throw(_("Select a valid manager action."))
	allowed_reasons = MANAGER_ACTION_REASONS[action]
	if allowed_reasons and reason not in allowed_reasons:
		frappe.throw(_("Select a reason that matches the action."))
	if not allowed_reasons:
		reason = ""
	owner = (owner or "").strip().lower()
	if action == "تأیید و اساین":
		if not owner:
			frappe.throw(_("برای ورود لید به فروش، کارشناس مسئول را انتخاب کنید."))
		caller_role = frappe.db.get_value("User", frappe.session.user, "custom_team_role_fa")
		target = frappe.db.get_value("User", owner, ["custom_owning_vertical", "custom_team_role_fa", "custom_team_manager"], as_dict=True) or {}
		target_vertical = (target.get("custom_owning_vertical") or "").strip()
		if caller_role == PLATFORM_MANAGER_ROLE and not (
			target.get("custom_team_role_fa") == PLATFORM_SPECIALIST_ROLE
			and target_vertical == PLATFORM_TEAM
			and target.get("custom_team_manager") == frappe.session.user
		):
			frappe.throw(_("مدیر پلتفرم فقط می‌تواند لید را به کارشناسان پلتفرم زیرمجموعه خودش اساین کند."))
		if owner != MASS_ACQUISITION_OWNER and target_vertical != PLATFORM_TEAM and target_vertical != doc.custom_owning_vertical:
			item = _taxonomy_by_category().get((category or "").strip())
			if not item or item["owning_vertical"] != target_vertical:
				frappe.throw(_("برای اساین به کارشناس ورتیکال دیگر، کتگوری درست همان ورتیکال را انتخاب کنید."))
			doc.custom_category_fa = item["category_fa"]
			doc.custom_super_category_fa = item["super_category_fa"]
			doc.custom_owning_vertical = item["owning_vertical"]
			doc.flags.leadops_taxonomy_authorized = True
		doc.flags.leadops_preserve_owner = True
		doc.flags.leadops_assignment_authorized = True
		doc.lead_owner = owner
		doc.status = "تخصیص داده شده"
	elif action == "بازگشت برای بررسی خودکار":
		scope = RECHECK_REASON_SCOPES[reason]
		doc.flags.leadops_preserve_owner = True
		doc.status = "نیازمند بررسی مجدد سایت" if scope == "validation" else "نیازمند تکمیل مجدد اطلاعات"
	elif action == "اضافه شدن به جذب انبوه":
		if not frappe.db.get_value("User", MASS_ACQUISITION_OWNER, "enabled"):
			frappe.throw(_("کاربر مسئول جذب انبوه فعال نیست."))
		doc.flags.leadops_assignment_authorized = True
		doc.lead_owner = MASS_ACQUISITION_OWNER
		doc.status = "اضافه شدن به جذب انبوه"
		doc.lost_reason = "Other"
		doc.lost_notes = reason
	elif action == "رد از فروش مستقیم":
		doc.status = "مختومه بدون جذب"
		doc.lost_reason = "Other"
		doc.lost_notes = reason
	doc.custom_manager_decision = action
	doc.custom_manager_reason = reason
	doc.custom_manager_return_reason = reason if action == "بازگشت برای بررسی خودکار" else ""
	doc.custom_manager_reject_reason = reason if action == "رد از فروش مستقیم" else ""
	doc.custom_manager_mass_reason = reason if action == "اضافه شدن به جذب انبوه" else ""
	doc.custom_manager_review_note = (note or "").strip()
	doc.save(ignore_permissions=True)
	detail = f"تصمیم مدیر: {action}" + (f" | دلیل: {reason}" if reason else "")
	doc.add_comment("Info", detail + (f" | توضیح: {note.strip()}" if note.strip() else "") + (f" | مسئول: {doc.lead_owner}" if doc.lead_owner else ""))
	frappe.db.commit()
	return {
		"lead": doc.name,
		"message": "تصمیم مدیر ثبت و مسئول/مرحله لید به‌روز شد.",
	}


@frappe.whitelist(methods=["POST"])
def close_duplicate_intake(lead: str, original: str, owner: str = "", message: str = ""):
	"""Close a manager-created duplicate and route the existing record.

	This is intentionally limited to the LeadOps integration identity because it
	updates read-only workflow fields after an exact normalized-domain match.
	"""
	if frappe.session.user not in {"Administrator", "leadops-integration@snapp-pay.local"}:
		frappe.throw(_("This operation is reserved for the LeadOps integration."), frappe.PermissionError)
	duplicate = frappe.get_doc("CRM Lead", lead)
	original_doc = frappe.get_doc("CRM Lead", original)
	original_values = {
		"status": "در انتظار بررسی مدیر",
		"custom_intake_result": message,
	}
	if owner:
		original_values["lead_owner"] = owner
	frappe.db.set_value("CRM Lead", original_doc.name, original_values, update_modified=True)
	# This is an integration-only system transition. Update atomically to avoid
	# the interactive Lost-status validator firing between individual fields.
	frappe.db.set_value("CRM Lead", duplicate.name, {
		"custom_intake_requested": 0,
		"custom_intake_result": message,
		"status": "مختومه بدون جذب",
		"lost_reason": "Other",
		"lost_notes": message or "رکورد تکراری",
		"custom_manager_decision": "رد از فروش مستقیم",
		"custom_manager_reject_reason": "رکورد تکراری",
		"custom_manager_review_status": "رکورد تکراری",
		"custom_manager_review_note": message,
	}, update_modified=True)
	frappe.db.commit()
	return {"lead": duplicate.name, "original": original_doc.name, "status": duplicate.status}


def _require_manager_for_direct_recheck():
	"""Specialists report technical rejection reasons through manager referral."""
	_require_manager()


@frappe.whitelist(methods=["POST"])
def register_sales_action(
	lead: str, action: str, result: str = "", note: str = "", next_action_at: str = ""
):
	"""Record a sales action and keep stage, timestamps and follow-up aligned."""
	doc = frappe.get_doc("CRM Lead", lead)
	_require_lead_access(doc)
	action = (action or "").strip()
	result = (result or "").strip()
	config = SALES_ACTIONS.get(action)
	if not config:
		frappe.throw(_("Select a valid sales action."))
	allowed_actions = SALES_ACTIONS_BY_STATUS.get(doc.status, set())
	if action not in allowed_actions:
		frappe.throw(_("این اقدام با مرحله فعلی لید سازگار نیست. صفحه را تازه‌سازی کنید و اقدام پیشنهادی را انتخاب کنید."))
	if action in SALES_RESULTS_BY_ACTION and not result:
		frappe.throw(_("Register the outcome of the contact or negotiation."))
	allowed_results = SALES_RESULTS_BY_ACTION.get(action)
	if allowed_results is not None and result.strip() not in allowed_results:
		frappe.throw(_("نتیجه انتخاب‌شده معتبر نیست."))
	if allowed_results is None and result and action not in HISTORICAL_LEAD_ACTIONS:
		frappe.throw(_("نتیجه انتخاب‌شده معتبر نیست."))
	if action in HISTORICAL_LEAD_ACTIONS and result and result != action:
		frappe.throw(_("نتیجه باید با اقدام وضعیت قبلی انتخاب‌شده یکسان باشد."))
	if (action == FAILED_CONTACT_ACTION or (result or "").strip() == "نیازمند پیگیری") and not next_action_at:
		frappe.throw(_("برای این نتیجه، زمان پیگیری بعدی را مشخص کنید."))
	if next_action_at and get_datetime(next_action_at) <= now_datetime():
		frappe.throw(_("زمان پیگیری بعدی باید در آینده باشد."))

	now = now_datetime()
	doc.status = config["status"]
	doc.custom_last_contact_at = now
	if config.get("touched"):
		doc.custom_touched = 1
		if not doc.custom_first_touched_at:
			doc.custom_first_touched_at = now
	if result and action not in MANAGER_REFERRAL_ACTIONS:
		doc.custom_negotiation_result = result.strip()
	if action in HISTORICAL_LEAD_ACTIONS:
		doc.custom_negotiation_result = action
		doc.custom_manager_decision = "در انتظار تصمیم"
		doc.custom_manager_reason = ""
		doc.custom_manager_review_status = f"گزارش کارشناس — {action}"
		doc.custom_manager_review_note = (note or "").strip()
		doc.custom_next_action_at = None
	elif action == "ارسال پیشنهاد رد به مدیر":
		doc.custom_manager_decision = "در انتظار تصمیم"
		doc.custom_manager_reason = ""
		doc.custom_manager_review_status = "گزارش کارشناس — پیشنهاد رد لید"
		doc.custom_manager_review_note = " | ".join(filter(None, [result.strip(), (note or "").strip()]))
		doc.custom_next_action_at = None
	if note:
		doc.custom_negotiation_note = note.strip()
	if config.get("date"):
		setattr(doc, config["date"], now)
	if next_action_at:
		doc.custom_next_action_at = get_datetime(next_action_at)
	elif action not in {FAILED_CONTACT_ACTION, "تماس برقرار شد", "مذاکره انجام شد"}:
		doc.custom_next_action_at = None
	doc.save()
	# Some CRM workflow hooks restore the previous manager decision while a lead
	# changes back to the manager queue.  Re-apply the controlled referral fields
	# after the status transition so the manager sees the specialist's actual
	# reason, without exposing these fields to raw UI editing.
	if action in MANAGER_REFERRAL_ACTIONS:
		review_status = f"گزارش کارشناس — {action}" if action in HISTORICAL_LEAD_ACTIONS else "گزارش کارشناس — پیشنهاد رد لید"
		review_note = (note or "").strip() if action in HISTORICAL_LEAD_ACTIONS else " | ".join(filter(None, [result, (note or "").strip()]))
		updates = {
			"custom_manager_decision": "در انتظار تصمیم",
			"custom_manager_reason": "",
			"custom_manager_review_status": review_status,
			"custom_manager_review_note": review_note,
		}
		frappe.db.set_value("CRM Lead", doc.name, updates, update_modified=False)
		doc.update(updates)
	doc.add_comment("Info", f"اقدام کارشناس: {action}" + (f" | نتیجه: {result.strip()}" if result else "") + (f" | توضیح: {note.strip()}" if note else "") + (f" | پیگیری بعدی: {next_action_at}" if next_action_at else "") + (" | برای بررسی وضعیت قبلی به مدیر ارجاع شد." if action in HISTORICAL_LEAD_ACTIONS else "") + (" | برای تصمیم نهایی رد به مدیر ارجاع شد." if action == "ارسال پیشنهاد رد به مدیر" else ""))

	# One open follow-up per lead prevents an action date from becoming an
	# invisible field that never reaches the specialist's daily work queue.
	open_tasks = frappe.get_all(
		"CRM Task",
		filters={"reference_doctype": "CRM Lead", "reference_docname": doc.name, "status": ["not in", ["Done", "Canceled"]]},
		pluck="name",
	)
	if next_action_at:
		task = frappe.get_doc("CRM Task", open_tasks[0]) if open_tasks else frappe.new_doc("CRM Task")
		task.title = f"پیگیری {doc.organization or doc.lead_name or doc.name}"
		task.reference_doctype = "CRM Lead"
		task.reference_docname = doc.name
		task.assigned_to = doc.lead_owner
		task.due_date = get_datetime(next_action_at)
		task.priority = "Medium"
		task.status = "Todo"
		task.description = note.strip() or f"پیگیری پس از: {action}"
		task.save(ignore_permissions=True)
	else:
		for task_name in open_tasks:
			frappe.db.set_value("CRM Task", task_name, "status", "Done")

	frappe.db.commit()
	return {"lead": doc.name, "status": doc.status, "message": "اقدام ثبت و صف پیگیری به‌روز شد."}


@frappe.whitelist()
def get_organizations():
	get_session_role_flags()

	organizations = frappe.qb.get_query(
		"CRM Organization",
		fields=["*"],
		order_by="name asc",
		distinct=True,
	).run(as_dict=1)

	return organizations
