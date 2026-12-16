SELECT
  count(*) FILTER (WHERE do_not_contact) AS excluded_total,
  count(*) FILTER (WHERE do_not_contact AND crm_sync_status='Synced') AS excluded_synced,
  count(*) FILTER (WHERE do_not_contact AND crm_sync_status='Retry') AS excluded_retry,
  count(*) FILTER (WHERE do_not_contact AND crm_sync_status='Pending') AS excluded_pending
FROM leads;

SELECT job_name,status,sum(processed) processed,sum(error_count) errors,max(finished_at) last_run
FROM job_runs
WHERE started_at >= now()-interval '30 minutes'
GROUP BY job_name,status
ORDER BY job_name,status;

SELECT crm_sync_error,count(*)
FROM leads
WHERE crm_sync_status='Retry' AND updated_at>=now()-interval '30 minutes'
GROUP BY crm_sync_error
ORDER BY count(*) DESC
LIMIT 10;

SELECT crm_sync_status,count(*)
FROM leads
WHERE do_not_contact
GROUP BY 1
ORDER BY 1;

SELECT status,sum(processed) processed,sum(error_count) errors,max(finished_at) last_run
FROM job_runs
WHERE job_name='crm_sync' AND started_at>=now()-interval '10 minutes'
GROUP BY status
ORDER BY status;

SELECT tgname,tgenabled
FROM pg_trigger
WHERE tgrelid='leads'::regclass AND NOT tgisinternal;
