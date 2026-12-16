"""Provision only an empty CRM Staging site; never import production data.

Run inside the Staging backend with:
    env/bin/python /tmp/bootstrap_staging.py --site crm-staging.local
The script is idempotent, but refuses to configure any other site by default.
"""
import argparse
import os

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

from crm.api import session

STATUSES = [
    ("در انتظار بررسی مدیر", "Open", "gray"),
    ("قبلاً فعال شده — عدم پیگیری", "Won", "teal"),
    ("نیازمند بررسی مجدد سایت", "On Hold", "orange"),
    ("نیازمند تکمیل مجدد اطلاعات", "On Hold", "orange"),
    ("اضافه شدن به جذب انبوه", "Lost", "purple"),
    ("آماده تخصیص", "Ongoing", "blue"),
    ("تخصیص داده شده", "Ongoing", "blue"),
    ("تلاش برای تماس", "Ongoing", "orange"),
    ("تماس اولیه انجام شد", "Ongoing", "orange"),
    ("در حال مذاکره", "Ongoing", "orange"),
    ("در انتظار پیگیری", "On Hold", "yellow"),
    ("پیش‌نویس قرارداد تأیید شد", "Ongoing", "green"),
    ("قرارداد ارسال شد", "Ongoing", "green"),
    ("قرارداد امضا و دریافت شد", "Ongoing", "green"),
    ("فعال‌سازی در حال انجام", "Ongoing", "cyan"),
    ("فعال‌سازی تکمیل شد", "Ongoing", "teal"),
    ("نمایش در اپلیکیشن", "Won", "teal"),
    ("مختومه بدون جذب", "Lost", "red"),
]


def options(values):
    return "\n".join(dict.fromkeys(values))


def field(name, label, fieldtype="Data", after=None, **values):
    result = {"fieldname": name, "label": label, "fieldtype": fieldtype}
    if after:
        result["insert_after"] = after
    result.update(values)
    return result


def lead_fields():
    """Fields used by the imported workflow on a fresh, empty Staging site.

    Stored Select values are additive. This preserves historic results while the
    backend limits what a new contact action may write.
    """
    return [
        field("custom_leadops_id", "شناسه LeadOps", after="organization", read_only=1),
        field("custom_owning_vertical", "ورتیکال مالک", "Select", "custom_leadops_id", options=options(["", *session.VERTICAL_MANAGERS, "Platform"]), read_only=1),
        field("custom_super_category_fa", "سوپرکتگوری", "Select", "custom_owning_vertical", options=options(sorted({r["super_category_fa"] for r in session._taxonomy_rows()})), read_only=1),
        field("custom_category_fa", "کتگوری", "Select", "custom_super_category_fa", options=options(sorted(session._taxonomy_by_category())), read_only=1),
        field("custom_priority_tier", "سطح اولویت", after="custom_category_fa", read_only=1),
        field("custom_validation_status", "وضعیت اعتبارسنجی", after="custom_priority_tier", read_only=1),
        field("custom_verification_status", "وضعیت وریفیکیشن", after="custom_validation_status", read_only=1),
        field("custom_sources", "منابع کشف", "Small Text", "custom_verification_status", read_only=1),
        *[
            field(name, label, "Int", after, read_only=1)
            for name, label, after in [
                ("custom_seo_score", "امتیاز SEO", "custom_sources"),
                ("custom_traffic_score", "سیگنال ترافیک", "custom_seo_score"),
                ("custom_sales_score", "سیگنال فروش", "custom_traffic_score"),
            ]
        ],
        field("custom_ssu_target_status", "وضعیت هدف‌گیری SSU", after="custom_sales_score", read_only=1),
        field("custom_manager_gate_section", "بررسی مدیر ورتیکال", "Section Break", "lead_owner"),
        field("custom_sales_followup_section", "پیگیری فروش", "Section Break", "lead_owner"),
        field("custom_next_action_at", "زمان اقدام بعدی", "Datetime", "custom_negotiation_note", read_only=1),
        field("custom_manager_decision", "اقدام مدیر", "Select", "custom_manager_gate_section", options=options(["در انتظار تصمیم", *session.MANAGER_ACTION_REASONS]), default="در انتظار تصمیم", read_only=1),
        field("custom_manager_review_status", "نتیجه سیستمی بررسی مدیر", after="custom_manager_review_note", default="در انتظار بررسی", read_only=1),
        field("custom_manager_reason", "دلیل ثبت‌شده تصمیم", after="custom_manager_mass_reason", read_only=1),
        field("custom_manager_review_note", "توضیح تکمیلی مدیر", "Small Text", "custom_manager_reason", read_only=1),
        field("custom_last_followup_result", "نتیجه آخرین پیگیری", "Small Text", "custom_next_action_at", read_only=1),
        field("custom_manager_return_reason", "دلیل بازگشت برای بررسی", "Select", "custom_manager_decision", options=options(session.RECHECK_REASON_SCOPES), read_only=1),
        field("custom_manager_reviewed_by", "بررسی کننده", "Link", "custom_manager_review_note", options="User", read_only=1),
        field("custom_manager_reviewed_at", "زمان بررسی مدیر", "Datetime", "custom_manager_reviewed_by", read_only=1),
        field("custom_intake_requested", "بررسی و ورود به بانک لید", "Check", "custom_manager_reviewed_at", default="0"),
        field("custom_sales_process_section", "فرایند جذب", "Section Break", "custom_intake_result"),
        field("custom_touched", "لید تاچ شده", "Check", "custom_sales_process_section", default="0", read_only=1),
        field("custom_intake_result", "نتیجه بازیابی", "Small Text", "custom_intake_requested", read_only=1),
        field("custom_first_touched_at", "زمان اولین تماس", "Datetime", "custom_touched", read_only=1),
        field("custom_last_contact_at", "زمان آخرین تماس", "Datetime", "custom_first_touched_at", read_only=1),
        field("custom_negotiation_result", "نتیجه مذاکره", "Select", "custom_last_contact_at", options=options(session.NEGOTIATION_RESULTS | session.HISTORICAL_LEAD_ACTIONS | session.CONTACT_RESULTS | session.FAILED_CONTACT_RESULTS), read_only=1),
        field("custom_negotiation_note", "شرح مذاکره", "Small Text", "custom_negotiation_result", read_only=1),
        field("custom_contract_section", "قرارداد و فعال سازی", "Section Break", "custom_next_action_at"),
        *[
            field(name, label, "Datetime", after, read_only=1)
            for name, label, after in [
                ("custom_draft_approved_at", "زمان تایید درفت قرارداد", "custom_contract_section"),
                ("custom_contract_sent_at", "زمان ارسال قرارداد", "custom_draft_approved_at"),
                ("custom_contract_signed_at", "زمان دریافت قرارداد امضا شده", "custom_contract_sent_at"),
                ("custom_activated_at", "زمان فعال سازی", "custom_contract_signed_at"),
                ("custom_app_visible_at", "زمان نمایش در اپ", "custom_activated_at"),
            ]
        ],
        field("custom_followup_overdue", "پیگیری عقب‌افتاده", "Check", "custom_next_action_at", default="0", read_only=1),
        field("custom_leadops_data_section", "اطلاعات Lead Collection", "Section Break", "custom_app_visible_at"),
        field("custom_source_url", "صفحه منبع", "Small Text", "custom_leadops_data_section", read_only=1),
        field("custom_website_status", "وضعیت پاسخ سایت", after="custom_source_url", read_only=1),
        field("custom_website_state", "وضعیت سایت", "Select", "custom_website_status", options=options(session.WEBSITE_STATES), read_only=1),
        field("custom_checkout_status", "وضعیت فروش آنلاین", "Select", "custom_website_state", options=options(session.CHECKOUT_STATES), read_only=1),
        field("custom_taxonomy_confidence", "اطمینان دسته بندی", "Int", "custom_checkout_status", read_only=1),
        field("custom_taxonomy_review_status", "وضعیت بررسی دسته بندی", after="custom_taxonomy_confidence", read_only=1),
        field("custom_priority_score", "امتیاز اولویت", "Float", "custom_taxonomy_review_status", read_only=1),
        field("custom_data_quality_score", "امتیاز کیفیت داده", "Int", "custom_priority_score", read_only=1),
        field("custom_purchase_flow_stage", "آخرین مرحله قابل دسترسی خرید", "Select", "custom_checkout_status", options=options(session.PURCHASE_STAGES), read_only=1),
        field("custom_funnel_entry_status", "وضعیت ورود به قیف", after="custom_data_quality_score", read_only=1),
        field("custom_purchase_flow_score", "امتیاز تجربه خرید", "Int", "custom_purchase_flow_stage", read_only=1),
        field("custom_funnel_entry_reason", "دلیل وضعیت ورود", "Small Text", "custom_funnel_entry_status", read_only=1),
        field("custom_purchase_flow_confidence", "اطمینان ارزیابی خرید", "Select", "custom_purchase_flow_score", options="کم\nمتوسط\nزیاد", read_only=1),
        field("custom_payment_gateways", "درگاه های پرداخت", "Small Text", "custom_funnel_entry_reason", read_only=1),
        field("custom_purchase_flow_issues", "مشکلات تجربه خرید", "Small Text", "custom_purchase_flow_confidence", read_only=1),
        field("custom_enamad_status", "وضعیت اینماد", "Select", "custom_payment_gateways", options=options(session.ENAMAD_STATES), read_only=1),
        field("custom_product_categories", "دسته های محصول", "Small Text", "custom_enamad_status", read_only=1),
        field("custom_contact_address", "آدرس کسب‌وکار", "Small Text", "custom_product_categories", read_only=1),
        field("custom_province", "استان", after="custom_contact_address", read_only=1),
        field("custom_verification_model_version", "نسخه روش ارزیابی", after="custom_purchase_flow_issues", read_only=1),
        field("custom_city", "شهر", after="custom_province", read_only=1),
        field("custom_verification_evidence", "شواهد قابل بررسی", "Small Text", "custom_verification_model_version", read_only=1),
        field("custom_website_infra", "زیرساخت سایت", after="custom_city", read_only=1),
        field("custom_network_access_status", "وضعیت دسترسی شبکه", "Select", "custom_verification_evidence", options=options(session.NETWORK_STATES), read_only=1),
        field("custom_first_seen_at", "اولین مشاهده", "Datetime", "custom_website_infra", read_only=1),
        *[
            field(name, label, "Int", after, read_only=1)
            for name, label, after in [
                ("custom_internal_link_count", "تعداد لینک داخلی", "custom_network_access_status"),
                ("custom_product_link_count", "تعداد لینک محصول", "custom_internal_link_count"),
                ("custom_sitemap_url_count", "تعداد آدرس در Sitemap", "custom_product_link_count"),
                ("custom_price_signal_count", "تعداد نشانه قیمت", "custom_sitemap_url_count"),
                ("custom_response_ms", "زمان پاسخ سایت", "custom_price_signal_count"),
            ]
        ],
        field("custom_last_seen_at", "آخرین مشاهده", "Datetime", "custom_first_seen_at", read_only=1),
        field("custom_checked_at", "آخرین اعتبارسنجی", "Datetime", "custom_last_seen_at", read_only=1),
        field("custom_verified_at", "آخرین وریفیکیشن", "Datetime", "custom_checked_at", read_only=1),
        field("custom_ssu_latest_status", "آخرین وضعیت SSU", after="custom_verified_at", read_only=1),
        field("custom_ssu_request_id", "شناسه درخواست SSU", after="custom_ssu_latest_status", read_only=1),
        field("custom_do_not_contact", "عدم پیگیری فروش", "Check", "custom_ssu_request_id", default="0", read_only=1),
        field("custom_do_not_contact_reason", "دلیل عدم پیگیری", "Small Text", "custom_do_not_contact", read_only=1),
        field("custom_contract_status", "وضعیت قرارداد موجود", after="custom_do_not_contact_reason", read_only=1),
        field("custom_contract_match_domain", "دامنه تطبیق قرارداد", after="custom_contract_status", read_only=1),
        field("custom_manager_reject_reason", "دلیل رد از فروش مستقیم", "Select", "custom_manager_return_reason", options=options(session.MANAGER_ACTION_REASONS["رد از فروش مستقیم"]), read_only=1),
        field("custom_manager_mass_reason", "دلیل جذب انبوه", "Select", "custom_manager_reject_reason", options=options(session.MANAGER_ACTION_REASONS["اضافه شدن به جذب انبوه"]), read_only=1),
    ]


def stored_result_options(current=""):
    """Add only missing stored values; never delete an existing Select option."""
    return list(dict.fromkeys([
        *(value.strip() for value in (current or "").splitlines() if value.strip()),
        *sorted(session.NEGOTIATION_RESULTS | session.HISTORICAL_LEAD_ACTIONS | session.CONTACT_RESULTS | session.FAILED_CONTACT_RESULTS),
    ]))


def configure():
    if frappe.local.site != "crm-staging.local":
        raise RuntimeError("Refusing to bootstrap anything other than crm-staging.local")
    if frappe.db.count("CRM Lead"):
        raise RuntimeError("Bootstrap requires an empty Staging lead table; no data is imported or rewritten")
    for role_name in ("Vertical Manager", "Acquisition Specialist"):
        if not frappe.db.exists("Role", role_name):
            frappe.get_doc({"doctype": "Role", "role_name": role_name, "desk_access": 1}).insert(ignore_permissions=True)
    for profile_name, roles in {
        "مدیر ورتیکال": ("Sales Manager", "Vertical Manager"),
        "کارشناس جذب": ("Sales User", "Acquisition Specialist"),
    }.items():
        profile = frappe.get_doc("Role Profile", profile_name) if frappe.db.exists("Role Profile", profile_name) else frappe.new_doc("Role Profile")
        profile.role_profile = profile_name
        existing_roles = {row.role for row in profile.roles}
        for role_name in roles:
            if role_name not in existing_roles:
                profile.append("roles", {"role": role_name})
        profile.save(ignore_permissions=True)
    for position, (name, status_type, color) in enumerate(STATUSES, 1):
        doc = frappe.get_doc("CRM Lead Status", name) if frappe.db.exists("CRM Lead Status", name) else frappe.new_doc("CRM Lead Status")
        doc.update({"lead_status": name, "type": status_type, "color": color, "position": position})
        doc.save(ignore_permissions=True)
    make_property_setter("CRM Lead", "status", "default", "در انتظار بررسی مدیر", "Data", validate_fields_for_doctype=False)
    create_custom_fields({"CRM Lead": lead_fields()}, update=True)
    negotiation_field = frappe.get_doc("Custom Field", "CRM Lead-custom_negotiation_result")
    negotiation_field.options = options(stored_result_options(negotiation_field.options))
    negotiation_field.save(ignore_permissions=True)
    create_custom_fields({"User": [
        field("custom_owning_vertical", "ورتیکال", "Select", "roles", options=options(["", *session.VERTICAL_MANAGERS, "Platform"])),
        field("custom_team_role_fa", "نقش در تیم جذب", "Select", "custom_owning_vertical", options=options(session.USER_ADMIN_ROLES)),
        field("custom_team_manager", "مدیر مستقیم", "Link", "custom_team_role_fa", options="User"),
    ]}, update=True)
    for name in ("custom_negotiation_result", "custom_manager_review_status", "custom_manager_reason", "custom_manager_review_note", "custom_next_action_at", "custom_negotiation_note"):
        make_property_setter("CRM Lead", name, "read_only", "1", "Check", validate_fields_for_doctype=False)
    if not frappe.db.exists("CRM Lost Reason", "Other"):
        frappe.get_doc({"doctype": "CRM Lost Reason", "lost_reason": "Other"}).insert(ignore_permissions=True)
    settings = frappe.get_single("FCRM Settings")
    settings.enable_forecasting = 0
    settings.enable_sales_hierarchy = 1
    settings.auto_update_expected_deal_value = 0
    settings.brand_name = "جذب مرچنت اسنپ‌پی — Staging"
    settings.save(ignore_permissions=True)
    if not frappe.db.exists("CRM Sales Hierarchy", {"user": "Administrator"}):
        frappe.get_doc({"doctype": "CRM Sales Hierarchy", "full_name": "Staging test root", "user": "Administrator", "is_group": 1}).insert(ignore_permissions=True)
    frappe.conf.mute_emails = 1
    frappe.clear_cache()
    frappe.db.commit()
    return {
        "site": frappe.local.site,
        "leads": frappe.db.count("CRM Lead"),
        "stored_result_options": len(frappe.get_meta("CRM Lead").get_field("custom_negotiation_result").options.splitlines()),
        "background_workers": "not deployed",
        "email": "muted",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--site", required=True)
    args = parser.parse_args()
    os.chdir("/home/frappe/frappe-bench/sites")
    frappe.init(site=args.site, sites_path="/home/frappe/frappe-bench/sites")
    frappe.connect()
    try:
        print(configure())
    finally:
        frappe.destroy()
