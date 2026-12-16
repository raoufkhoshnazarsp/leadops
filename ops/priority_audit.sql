SELECT count(*) total,
 count(*) FILTER (WHERE domain IS NULL OR domain='') missing_domain,
 count(*)-count(DISTINCT domain) duplicate_domains,
 count(*) FILTER (WHERE validation_status='Pending') validation_pending,
 count(*) FILTER (WHERE verification_status IS NULL OR verification_status IN ('','Pending','Retry')) verification_pending,
 count(*) FILTER (WHERE owning_vertical IS NULL OR owning_vertical='') vertical_missing,
 count(*) FILTER (WHERE category_fa IS NULL OR category_fa='') category_missing,
 count(*) FILTER (WHERE funnel_entry_status='Ready') funnel_ready
FROM leads;

SELECT source_id,count(*) observations,count(DISTINCT lead_id) unique_leads,max(last_seen_utc) last_seen
FROM lead_sources GROUP BY source_id ORDER BY source_id;

SELECT source_tab,count(*) records,count(*) FILTER(WHERE lead_id IS NOT NULL) linked,
 count(*) FILTER(WHERE sales_target_status='Eligible - 14d Stalled') eligible,max(last_seen_utc) last_seen
FROM ssu_applications GROUP BY source_tab ORDER BY source_tab;

SELECT job_name,status,count(*) runs,coalesce(sum(processed),0) processed,coalesce(sum(error_count),0) errors,max(finished_at) last_run
FROM job_runs WHERE started_at>=now()-interval '24 hours' GROUP BY job_name,status ORDER BY job_name,status;
