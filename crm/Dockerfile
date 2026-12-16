FROM snapp/frappe-crm:v1.86.0-vazir

USER root
COPY overrides/Lead.vue /home/frappe/frappe-bench/apps/crm/frontend/src/pages/Lead.vue
COPY overrides/MobileLead.vue /home/frappe/frappe-bench/apps/crm/frontend/src/pages/MobileLead.vue
COPY overrides/LeadWorkflowPanel.vue /home/frappe/frappe-bench/apps/crm/frontend/src/components/LeadWorkflowPanel.vue
COPY overrides/LeadModal.vue /home/frappe/frappe-bench/apps/crm/frontend/src/components/Modals/LeadModal.vue
COPY overrides/ViewControls.vue /home/frappe/frappe-bench/apps/crm/frontend/src/components/ViewControls.vue
COPY overrides/ListBulkActions.vue /home/frappe/frappe-bench/apps/crm/frontend/src/components/ListBulkActions.vue
COPY overrides/Activities.vue /home/frappe/frappe-bench/apps/crm/frontend/src/components/Activities/Activities.vue
COPY overrides/DataFields.vue /home/frappe/frappe-bench/apps/crm/frontend/src/components/Activities/DataFields.vue
COPY overrides/Filter.vue /home/frappe/frappe-bench/apps/crm/frontend/src/components/Filter.vue
COPY overrides/ListFooter.vue /home/frappe/frappe-bench/apps/crm/frontend/node_modules/frappe-ui/src/components/ListView/ListFooter.vue
COPY overrides/Leads.vue /home/frappe/frappe-bench/apps/crm/frontend/src/pages/Leads.vue
COPY overrides/Tasks.vue /home/frappe/frappe-bench/apps/crm/frontend/src/pages/Tasks.vue
COPY overrides/ActivityHeader.vue /home/frappe/frappe-bench/apps/crm/frontend/src/components/Activities/ActivityHeader.vue
COPY overrides/AppSidebar.vue /home/frappe/frappe-bench/apps/crm/frontend/src/components/Layouts/AppSidebar.vue
COPY overrides/Settings.vue /home/frappe/frappe-bench/apps/crm/frontend/src/components/Settings/Settings.vue
COPY overrides/Users.vue /home/frappe/frappe-bench/apps/crm/frontend/src/components/Settings/Users.vue
COPY overrides/OperationalUserPage.vue /home/frappe/frappe-bench/apps/crm/frontend/src/components/Settings/OperationalUserPage.vue
COPY overrides/EditOperationalUserPage.vue /home/frappe/frappe-bench/apps/crm/frontend/src/components/Settings/EditOperationalUserPage.vue
COPY overrides/navigation.js /home/frappe/frappe-bench/apps/crm/frontend/src/utils/navigation.js
COPY overrides/AssignToBody.vue /home/frappe/frappe-bench/apps/crm/frontend/src/components/AssignToBody.vue
COPY overrides/DashboardItem.vue /home/frappe/frappe-bench/apps/crm/frontend/src/components/Dashboard/DashboardItem.vue
COPY overrides/Scoreboard.vue /home/frappe/frappe-bench/apps/crm/frontend/src/pages/Scoreboard.vue
COPY overrides/router.js /home/frappe/frappe-bench/apps/crm/frontend/src/router.js
COPY overrides/session.py /home/frappe/frappe-bench/apps/crm/crm/api/session.py
COPY taxonomy.json /home/frappe/frappe-bench/apps/crm/crm/api/leadops_taxonomy.json
COPY overrides/dashboard.py /home/frappe/frappe-bench/apps/crm/crm/api/dashboard.py
COPY overrides/fa.po /home/frappe/frappe-bench/apps/crm/crm/locale/fa.po
COPY vazirmatn-global.css /tmp/vazirmatn-global.css
COPY snapp-pay-logo.png /tmp/snapp-pay-logo.png
RUN set -eux; \
    printf '\n@frappe.whitelist()\ndef boot_config():\n\treturn {"enabled": False}\n' >> /home/frappe/frappe-bench/apps/frappe/frappe/utils/telemetry/pulse/client.py; \
    printf '\n# LeadOps data integrity and assignment synchronization\ndoc_events = globals().get("doc_events", {})\ndoc_events.setdefault("CRM Lead", {}).update({"validate": "crm.api.session.validate_lead_taxonomy", "on_update": "crm.api.session.sync_lead_owner_assignment", "on_trash": "crm.api.session.prevent_lead_deletion"})\n' >> /home/frappe/frappe-bench/apps/crm/crm/hooks.py; \
    printf '\n# Hide contracted merchants from non-admin operational panels\npermission_query_conditions["CRM Lead"] = "crm.api.session.lead_permission_query_conditions"\nhas_permission["CRM Lead"] = "crm.api.session.lead_has_permission"\n' >> /home/frappe/frappe-bench/apps/crm/crm/hooks.py; \
    printf '\n# Refresh the materialized overdue queue every five minutes\nscheduler_events = globals().get("scheduler_events", {})\nscheduler_events.setdefault("cron", {}).setdefault("*/5 * * * *", []).append("crm.api.session.refresh_followup_overdue_flags")\n' >> /home/frappe/frappe-bench/apps/crm/crm/hooks.py; \
    cd /home/frappe/frappe-bench/apps/crm/frontend; \
    yarn build; \
    assets=/home/frappe/frappe-bench/apps/crm/crm/public/frontend/assets; \
    font_dir="$assets/leadops-fonts"; \
    mkdir -p "$font_dir"; \
    cp /tmp/snapp-pay-logo.png "$assets/snapp-pay-logo.png"; \
    for weight in Regular Medium SemiBold Bold; do \
      curl -fsSL "https://cdn.jsdelivr.net/npm/vazirmatn@33.0.3/fonts/webfonts/Vazirmatn-${weight}.woff2" -o "$font_dir/Vazirmatn-${weight}.woff2"; \
    done; \
    for css in "$assets"/index-*.css; do \
      grep -q leadops-vazirmatn-global "$css" || cat /tmp/vazirmatn-global.css >> "$css"; \
    done; \
    sed -i -E 's#(index-[A-Za-z0-9_-]+\.css)#\1?v=snapp-pay-82#g; s#<title>[^<]*</title>#<title>سامانه جذب مرچنت اسنپ‌پی</title>#g' /home/frappe/frappe-bench/apps/crm/crm/public/frontend/index.html; \
    printf '\n/* leadops-cache-refresh-v82 */\nself.addEventListener("install",()=>self.skipWaiting());self.addEventListener("activate",e=>e.waitUntil(caches.keys().then(keys=>Promise.all(keys.map(k=>caches.delete(k)))).then(()=>self.clients.claim())));\n' >> /home/frappe/frappe-bench/apps/crm/crm/public/frontend/sw.js; \
    chown -R frappe:root "$font_dir"; \
    rm /tmp/vazirmatn-global.css
USER frappe

