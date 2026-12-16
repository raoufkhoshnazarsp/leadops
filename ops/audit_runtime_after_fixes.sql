SELECT indexname FROM pg_indexes WHERE indexname='ix_leads_crm_refresh';

SELECT job_name,status,sum(processed) processed,sum(error_count) errors,count(*) runs,
       min(started_at) first_run,max(finished_at) last_run
FROM job_runs
WHERE started_at >= now()-interval '30 minutes'
GROUP BY 1,2 ORDER BY 1,2;

SELECT count(*) FILTER (WHERE status='open') open_notifications FROM notifications;

SELECT count(*) FILTER (WHERE crm_lead_name IS NOT NULL AND crm_synced_at<updated_at) crm_refresh_pending,
       count(*) FILTER (WHERE NULLIF(btrim(contact_phone),'') IS NOT NULL OR NULLIF(btrim(contact_email),'') IS NOT NULL) contactable
FROM leads;
