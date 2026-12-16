SELECT worker_id, status, count(*) AS runs,
       coalesce(sum(processed), 0) AS processed,
       max(finished_at) AS last_run
FROM job_runs
WHERE finished_at > now() - interval '24 hours'
  AND job_name = 'collect'
GROUP BY worker_id, status
ORDER BY last_run DESC;

SELECT source_id, cursor_value, last_status, failures, next_run_at,
       lease_owner, lease_until, last_message
FROM source_state
ORDER BY source_id;
