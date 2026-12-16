"""Preview or apply taxonomy-v2 to existing PostgreSQL leads."""
from __future__ import annotations

import argparse
import json
import os
from collections import Counter

import psycopg
from psycopg.rows import dict_row

from taxonomy_engine import classify_fields


def evidence(row):
    p = row["payload"] or {}
    return {
        "business_name": row.get("business_name") or p.get("business_name"),
        "seo_title": p.get("seo_title"),
        "seo_h1": p.get("seo_h1"),
        "seo_meta_description": p.get("seo_meta_description"),
        "source_hint": " | ".join(str(p.get(k) or "") for k in
                                  ("source_hint", "source_category", "source_category_name", "introduction", "description")),
        "product_categories": p.get("product_categories"),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    db = os.environ["DATABASE_URL"]
    with psycopg.connect(db, row_factory=dict_row) as conn:
        sql = "SELECT lead_id,domain,business_name,owning_vertical,super_category_fa,category_fa,taxonomy_confidence,taxonomy_review_status,funnel_entry_status,funnel_entry_reason,verification_status,website_state,do_not_contact,payload FROM leads ORDER BY lead_id"
        if args.limit:
            sql += " LIMIT %s"
            rows = conn.execute(sql, (args.limit,)).fetchall()
        else:
            rows = conn.execute(sql).fetchall()
        changes = []
        distribution = Counter()
        manager_confirmed = 0
        for row in rows:
            # A manager decision is stronger than an automated model refresh.
            # Preserve it during full-dataset reclassification.
            if (row.get("payload") or {}).get("manager_taxonomy_correction"):
                manager_confirmed += 1
                distribution[row.get("category_fa") or "بدون دسته قطعی"] += 1
                continue
            result = classify_fields(evidence(row))
            distribution[result.category_fa or "بدون دسته قطعی"] += 1
            old = (row["owning_vertical"], row["super_category_fa"], row["category_fa"])
            new = (result.owning_vertical, result.super_category_fa, result.category_fa)
            if old != new or row["taxonomy_review_status"] != result.review_status:
                changes.append((row, result))
        print(json.dumps({
            "mode": "apply" if args.apply else "preview", "rows": len(rows),
            "changed": len(changes), "unchanged": len(rows) - len(changes),
            "classified": len(rows) - distribution["بدون دسته قطعی"],
            "needs_review": distribution["بدون دسته قطعی"],
            "manager_confirmed_preserved": manager_confirmed,
            "top_categories": distribution.most_common(25),
            "examples": [{"domain": r["domain"], "name": r["business_name"],
                          "old": r["category_fa"], "new": x.category_fa,
                          "confidence": x.confidence, "status": x.review_status,
                          "evidence": list(x.evidence)} for r, x in changes[:30]],
        }, ensure_ascii=False, default=str, indent=2))
        if not args.apply:
            conn.rollback()
            return
        with conn.transaction():
            conn.execute("""CREATE TABLE IF NOT EXISTS taxonomy_reclassification_audit (
              lead_id text NOT NULL, run_at timestamptz NOT NULL DEFAULT now(), model_version text NOT NULL,
              old_vertical text,old_super_category text,old_category text,old_confidence int,old_review_status text,
              new_vertical text,new_super_category text,new_category text,new_confidence int,new_review_status text,
              evidence jsonb, PRIMARY KEY(lead_id,run_at))""")
            for row, result in changes:
                conn.execute("""INSERT INTO taxonomy_reclassification_audit(
                  lead_id,model_version,old_vertical,old_super_category,old_category,old_confidence,old_review_status,
                  new_vertical,new_super_category,new_category,new_confidence,new_review_status,evidence)
                  VALUES(%s,'v2.1-deep-reference',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)""",
                  (row["lead_id"],row["owning_vertical"],row["super_category_fa"],row["category_fa"],
                   row["taxonomy_confidence"],row["taxonomy_review_status"],result.owning_vertical,
                   result.super_category_fa,result.category_fa,result.confidence,result.review_status,
                   json.dumps({"matched": result.evidence, "runner_up": result.runner_up}, ensure_ascii=False)))
                payload = {**(row["payload"] or {}), "owning_vertical": result.owning_vertical,
                           "super_category_fa": result.super_category_fa, "category_fa": result.category_fa,
                           "taxonomy_confidence": result.confidence, "taxonomy_review_status": result.review_status,
                           "taxonomy_evidence": list(result.evidence), "taxonomy_runner_up": result.runner_up,
                           "taxonomy_model_version": "v2.1-deep-reference"}
                missing = not result.category_fa
                eligible = bool(
                    result.category_fa
                    and result.owning_vertical
                    and result.super_category_fa
                    and row.get("verification_status") == "Verified"
                    and row.get("website_state") in ("up", "network-restricted")
                    and not row.get("do_not_contact")
                )
                conn.execute("""UPDATE leads SET owning_vertical=%s,super_category_fa=%s,category_fa=%s,
                  taxonomy_confidence=%s,taxonomy_review_status=%s,payload=%s::jsonb,
                  funnel_entry_status=CASE WHEN %s THEN 'Needs Review' WHEN %s THEN 'Ready' ELSE funnel_entry_status END,
                  funnel_entry_reason=CASE WHEN %s THEN 'دسته‌بندی کسب‌وکار نیازمند بررسی انسانی است' WHEN %s THEN 'آماده ورود به فرایند جذب' ELSE funnel_entry_reason END,
                  verification_refresh_needed=CASE WHEN %s AND do_not_contact=false THEN true ELSE verification_refresh_needed END,
                  crm_sync_status=CASE WHEN crm_lead_name IS NOT NULL OR %s THEN 'Pending' ELSE crm_sync_status END,
                  crm_sync_attempts=0,next_crm_sync_at=NULL,updated_at=now() WHERE lead_id=%s""",
                  (*new_values(result), json.dumps(payload,ensure_ascii=False,default=str),
                   missing, eligible, missing, eligible, missing, eligible, row["lead_id"]))
        print(json.dumps({"applied": len(changes), "audit_table": "taxonomy_reclassification_audit"}, ensure_ascii=False))


def new_values(result):
    return (result.owning_vertical,result.super_category_fa,result.category_fa,
            result.confidence,result.review_status)


if __name__ == "__main__":
    main()
