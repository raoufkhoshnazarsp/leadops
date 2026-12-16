import json
import frappe

frappe.init(site="crm.snapp-pay.local")
frappe.connect()
try:
    meta = frappe.get_meta("CRM Lead")
    print(json.dumps({
        "name": meta.name,
        "fields": [
            {"fieldname": f.fieldname, "label": f.label, "fieldtype": f.fieldtype, "reqd": f.reqd}
            for f in meta.fields
            if f.fieldname
        ],
    }, ensure_ascii=False))
finally:
    frappe.destroy()
