WITH scored AS (
  SELECT lead_id,
         LEAST(100, ROUND(
           COALESCE(sales_signal_score,0) * 0.65
           + COALESCE(traffic_signal_score,0) * 0.25
           + 10
           + CASE WHEN NULLIF(btrim(contact_phone),'') IS NOT NULL
                        OR NULLIF(btrim(contact_email),'') IS NOT NULL
                        OR (jsonb_typeof(payload->'phone')='array' AND jsonb_array_length(payload->'phone')>0)
                        OR (jsonb_typeof(payload->'email')='array' AND jsonb_array_length(payload->'email')>0)
                        OR (jsonb_typeof(payload->'phone')='string' AND NULLIF(btrim(payload->>'phone'),'') IS NOT NULL)
                        OR (jsonb_typeof(payload->'email')='string' AND NULLIF(btrim(payload->>'email'),'') IS NOT NULL)
                  THEN 10 ELSE 0 END
         ))::real AS new_score,
         verification_status
  FROM leads
  WHERE sales_signal_score IS NOT NULL OR traffic_signal_score IS NOT NULL
), recalculated AS (
  SELECT lead_id,new_score,
         CASE WHEN new_score>=75 AND verification_status='Verified' THEN 'P1'
              WHEN new_score>=55 THEN 'P2'
              WHEN new_score>=35 THEN 'P3'
              ELSE 'Low' END AS new_tier
  FROM scored
)
UPDATE leads l
SET priority_score=r.new_score,
    priority_tier=r.new_tier,
    updated_at=now()
FROM recalculated r
WHERE l.lead_id=r.lead_id
  AND (l.priority_score IS DISTINCT FROM r.new_score OR l.priority_tier IS DISTINCT FROM r.new_tier);

SELECT count(*) FILTER (WHERE NULLIF(btrim(contact_phone),'') IS NOT NULL OR NULLIF(btrim(contact_email),'') IS NOT NULL) AS contactable,
       count(*) FILTER (WHERE priority_tier='P1') AS p1,
       count(*) FILTER (WHERE priority_tier='P2') AS p2,
       count(*) FILTER (WHERE priority_tier='P3') AS p3,
       count(*) FILTER (WHERE priority_tier='Low') AS low
FROM leads;
