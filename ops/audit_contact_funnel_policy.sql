SELECT
 count(*) FILTER (WHERE funnel_entry_status='Ready') AS ready_total,
 count(*) FILTER (WHERE funnel_entry_status='Ready' AND NULLIF(btrim(contact_phone),'') IS NULL AND NULLIF(btrim(contact_email),'') IS NULL) AS ready_without_contact,
 count(*) FILTER (WHERE funnel_entry_status='Ready' AND NULLIF(btrim(contact_phone),'') IS NULL AND NULLIF(btrim(contact_email),'') IS NULL AND crm_lead_name IS NOT NULL) AS no_contact_already_in_crm,
 count(*) FILTER (WHERE funnel_entry_status='Ready' AND NULLIF(btrim(contact_phone),'') IS NULL AND NULLIF(btrim(contact_email),'') IS NULL AND crm_lead_name IS NULL) AS no_contact_waiting_crm,
 count(*) FILTER (WHERE funnel_entry_status='Ready' AND (NULLIF(btrim(contact_phone),'') IS NOT NULL OR NULLIF(btrim(contact_email),'') IS NOT NULL)) AS ready_with_contact
FROM leads;
