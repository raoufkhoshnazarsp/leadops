SELECT crm_sync_status,count(*)
FROM leads
WHERE funnel_entry_status='Ready'
GROUP BY crm_sync_status
ORDER BY crm_sync_status;

SELECT lead_id,domain,crm_sync_status,crm_lead_name,crm_sync_attempts,crm_sync_error
FROM leads
WHERE crm_sync_status IN ('Synced','Retry')
ORDER BY coalesce(crm_synced_at,next_crm_sync_at) DESC NULLS LAST
LIMIT 10;
