SELECT count(*) FILTER (WHERE crm_lead_name IS NOT NULL AND crm_synced_at < updated_at) AS crm_refresh_pending,
       round((avg(priority_score) FILTER (WHERE NULLIF(btrim(contact_phone),'') IS NOT NULL OR NULLIF(btrim(contact_email),'') IS NOT NULL))::numeric,1) AS contact_avg,
       round((avg(priority_score) FILTER (WHERE NULLIF(btrim(contact_phone),'') IS NULL AND NULLIF(btrim(contact_email),'') IS NULL))::numeric,1) AS no_contact_avg
FROM leads;

SELECT funnel_entry_status,priority_tier,count(*)
FROM leads
GROUP BY 1,2
ORDER BY 1,2;
