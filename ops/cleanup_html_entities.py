"""Decode HTML entities in merchant names and queue changed leads for CRM sync."""

import html
import os
import re

import psycopg
from psycopg.rows import dict_row


def clean(value: str) -> str:
    value = html.unescape(value or "")
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", value)
    return re.sub(r"\s+", " ", value).strip()[:140]


with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
    rows = conn.execute(
        "SELECT lead_id, business_name FROM leads "
        "WHERE business_name ~ '&(#x?[0-9A-Fa-f]+|[A-Za-z]+);' OR business_name LIKE '%<%>%'"
    ).fetchall()
    changed = 0
    for row in rows:
        normalized = clean(row["business_name"])
        if normalized and normalized != row["business_name"]:
            conn.execute(
                "UPDATE leads SET business_name=%s, updated_at=now(), "
                "crm_sync_status=CASE WHEN crm_lead_name IS NULL THEN crm_sync_status ELSE 'Pending' END, "
                "next_crm_sync_at=now(), crm_sync_attempts=0 WHERE lead_id=%s",
                (normalized, row["lead_id"]),
            )
            changed += 1
    print({"candidates": len(rows), "changed": changed})
