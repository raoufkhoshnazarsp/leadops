SELECT
 count(*) FILTER (WHERE NULLIF(btrim(contact_phone),'') IS NOT NULL OR NULLIF(btrim(contact_email),'') IS NOT NULL) AS normalized_contact,
 count(*) FILTER (WHERE NULLIF(btrim(contact_phone),'') IS NULL AND jsonb_typeof(payload->'phone')='array' AND jsonb_array_length(payload->'phone')>0) AS phone_only_payload_array,
 count(*) FILTER (WHERE NULLIF(btrim(contact_email),'') IS NULL AND jsonb_typeof(payload->'email')='array' AND jsonb_array_length(payload->'email')>0) AS email_only_payload_array,
 count(*) FILTER (WHERE NULLIF(btrim(contact_phone),'') IS NULL AND jsonb_typeof(payload->'phone')='string' AND NULLIF(btrim(payload->>'phone'),'') IS NOT NULL) AS phone_only_payload_string,
 count(*) FILTER (WHERE NULLIF(btrim(contact_email),'') IS NULL AND jsonb_typeof(payload->'email')='string' AND NULLIF(btrim(payload->>'email'),'') IS NOT NULL) AS email_only_payload_string
FROM leads;

SELECT payload->'phone' AS phone, payload->'email' AS email
FROM leads
WHERE contact_phone IS NULL AND contact_email IS NULL
  AND ((jsonb_typeof(payload->'phone')='array' AND jsonb_array_length(payload->'phone')>0)
    OR (jsonb_typeof(payload->'email')='array' AND jsonb_array_length(payload->'email')>0))
LIMIT 10;

SELECT contact_phone,contact_email,payload->>'phone' AS payload_phone,payload->>'email' AS payload_email
FROM leads
WHERE (contact_phone IS NULL AND jsonb_typeof(payload->'phone')='string' AND NULLIF(btrim(payload->>'phone'),'') IS NOT NULL)
   OR (contact_email IS NULL AND jsonb_typeof(payload->'email')='string' AND NULLIF(btrim(payload->>'email'),'') IS NOT NULL)
LIMIT 15;
