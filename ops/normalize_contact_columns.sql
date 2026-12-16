WITH candidates AS (
  SELECT l.lead_id,
         (SELECT btrim(token)
          FROM regexp_split_to_table(COALESCE(l.payload->>'phone',''), '\s*\|\s*') token
          WHERE regexp_replace(token,'[^0-9+]','','g') ~ '^(\+?98|0098|0)?[0-9]{8,11}$'
          LIMIT 1) AS phone,
         (SELECT lower(btrim(token))
          FROM regexp_split_to_table(COALESCE(l.payload->>'email',''), '\s*\|\s*') token
          WHERE btrim(token) ~* '^[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}$'
          LIMIT 1) AS email
  FROM leads l
  WHERE NULLIF(btrim(l.contact_phone),'') IS NULL
     OR NULLIF(btrim(l.contact_email),'') IS NULL
), updated AS (
  UPDATE leads l
  SET contact_phone=COALESCE(NULLIF(btrim(l.contact_phone),''),c.phone),
      contact_email=COALESCE(NULLIF(btrim(l.contact_email),''),c.email)
  FROM candidates c
  WHERE l.lead_id=c.lead_id
    AND (c.phone IS NOT NULL OR c.email IS NOT NULL)
    AND (l.contact_phone IS DISTINCT FROM COALESCE(NULLIF(btrim(l.contact_phone),''),c.phone)
      OR l.contact_email IS DISTINCT FROM COALESCE(NULLIF(btrim(l.contact_email),''),c.email))
  RETURNING l.lead_id
)
SELECT count(*) AS normalized_rows FROM updated;

SELECT count(*) FILTER (WHERE NULLIF(btrim(contact_phone),'') IS NOT NULL OR NULLIF(btrim(contact_email),'') IS NOT NULL) AS contactable,
       count(*) FILTER (WHERE NULLIF(btrim(contact_phone),'') IS NOT NULL) AS with_phone,
       count(*) FILTER (WHERE NULLIF(btrim(contact_email),'') IS NOT NULL) AS with_email
FROM leads;
