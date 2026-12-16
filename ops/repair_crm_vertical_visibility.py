import json
import os

import frappe

SITE = "crm.snapp-pay.local"
OWNERS = json.loads(os.environ.get("CRM_VERTICAL_OWNERS", "{}"))


def run():
    changed = {}
    for vertical, manager in OWNERS.items():
        if not frappe.db.exists("User", manager):
            raise RuntimeError(f"Missing manager user: {manager}")
        # A newly synced lead belongs to the vertical manager until that manager
        # assigns it to a specialist. Existing specialist ownership is preserved.
        count = frappe.db.sql(
            """update `tabCRM Lead`
               set lead_owner=%s
               where custom_owning_vertical=%s
                 and (lead_owner is null or lead_owner='' or lead_owner='Administrator')""",
            (manager, vertical),
        )
        changed[vertical] = count
    frappe.clear_cache()
    frappe.db.commit()
    visible = {}
    for vertical, manager in OWNERS.items():
        frappe.set_user(manager)
        visible[vertical] = len(frappe.get_list("CRM Lead", pluck="name", limit_page_length=20))
    frappe.set_user("Administrator")
    print(json.dumps({"updated": changed, "visible_sample": visible}, ensure_ascii=False))


if __name__ == "__main__":
    frappe.init(site=SITE, sites_path="/home/frappe/frappe-bench/sites")
    frappe.connect()
    try:
        run()
    finally:
        frappe.destroy()
