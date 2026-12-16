"""Fill only missing taxonomy from the merchant's own SSU category evidence.

Existing classifications and manager corrections are never overwritten.
"""
from __future__ import annotations

import argparse
import json
import os
from collections import Counter

import psycopg
from psycopg.rows import dict_row

from taxonomy_engine import classify_fields


def first(raw: dict, *keys: str) -> str:
    for key in keys:
        value = str(raw.get(key) or "").strip()
        if value:
            return value
    return ""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        rows = conn.execute("""
          SELECT l.*,a.raw_data
          FROM leads l
          JOIN LATERAL (
            SELECT raw_data FROM ssu_applications a
            WHERE a.lead_id=l.lead_id
            ORDER BY
              (nullif(a.raw_data->>'Category (fa)','') IS NOT NULL
               OR nullif(a.raw_data->>'دسته بندی','') IS NOT NULL) DESC,
              a.source_created_at DESC NULLS LAST,a.updated_at DESC
            LIMIT 1
          ) a ON true
          WHERE nullif(btrim(l.category_fa),'') IS NULL
            AND NOT l.do_not_contact
        """).fetchall()
        accepted=[]; distribution=Counter(); with_hint=0
        for row in rows:
            raw=row["raw_data"] or {}; p=row["payload"] or {}
            category=first(raw,"Category (fa)","دسته بندی","category","Category")
            store_type=first(raw,"نوع فروشگاه","Store Type")
            if category or store_type: with_hint+=1
            result=classify_fields({
                "business_name":row.get("business_name"),
                "seo_title":p.get("seo_title"),"seo_h1":p.get("seo_h1"),
                "seo_meta_description":p.get("seo_meta_description"),
                "source_hint":" | ".join(x for x in (category,store_type) if x),
                "product_categories":p.get("product_categories"),
            })
            if not result.category_fa:
                continue
            # An SSU dropdown alone cannot tell whether a restaurant-related
            # merchant sells equipment/packaged goods or provides hospitality.
            # Services therefore need independent website/name evidence.
            if result.owning_vertical == "Services" and not any(
                e.startswith(("business_name:", "seo_title:", "seo_h1:", "seo_meta_description:"))
                for e in result.evidence
            ):
                continue
            accepted.append((row,result,category,store_type))
            distribution[result.category_fa]+=1
        report={"mode":"apply" if args.apply else "preview","candidates":len(rows),
                "with_ssu_hint":with_hint,"classified":len(accepted),
                "top_categories":distribution.most_common(20),
                "examples":[{"domain":r["domain"],"name":r["business_name"],
                  "ssu_category":category,"new":result.category_fa,
                  "vertical":result.owning_vertical,"confidence":result.confidence,
                  "evidence":list(result.evidence)}
                  for r,result,category,_ in accepted[:30]]}
        print(json.dumps(report,ensure_ascii=False,default=str,indent=2))
        if not args.apply:
            conn.rollback(); return
        with conn.transaction():
            conn.execute("""CREATE TABLE IF NOT EXISTS taxonomy_reclassification_audit (
              lead_id text NOT NULL, run_at timestamptz NOT NULL DEFAULT now(), model_version text NOT NULL,
              old_vertical text,old_super_category text,old_category text,old_confidence int,old_review_status text,
              new_vertical text,new_super_category text,new_category text,new_confidence int,new_review_status text,
              evidence jsonb, PRIMARY KEY(lead_id,run_at))""")
            for row,result,category,store_type in accepted:
                payload={**(row["payload"] or {}),"source_category":category,
                         "source_category_name":category,"description":store_type,
                         "taxonomy_evidence":list(result.evidence),
                         "taxonomy_runner_up":result.runner_up,
                         "taxonomy_model_version":"v2.2-ssu-evidence"}
                eligible=(row.get("verification_status")=="Verified"
                          and row.get("website_state") in ("up","network-restricted"))
                conn.execute("""INSERT INTO taxonomy_reclassification_audit(
                  lead_id,model_version,old_vertical,old_super_category,old_category,old_confidence,old_review_status,
                  new_vertical,new_super_category,new_category,new_confidence,new_review_status,evidence)
                  VALUES(%s,'v2.2-ssu-evidence',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)""",
                  (row["lead_id"],row["owning_vertical"],row["super_category_fa"],row["category_fa"],
                   row["taxonomy_confidence"],row["taxonomy_review_status"],result.owning_vertical,
                   result.super_category_fa,result.category_fa,result.confidence,result.review_status,
                   json.dumps({"matched":result.evidence,"ssu_category":category},ensure_ascii=False)))
                conn.execute("""UPDATE leads SET owning_vertical=%s,super_category_fa=%s,category_fa=%s,
                  taxonomy_confidence=%s,taxonomy_review_status=%s,payload=%s::jsonb,
                  funnel_entry_status=CASE WHEN %s THEN 'Ready' ELSE funnel_entry_status END,
                  funnel_entry_reason=CASE WHEN %s THEN 'آماده ورود به فرایند جذب' ELSE funnel_entry_reason END,
                  crm_sync_status=CASE WHEN %s THEN 'Pending' ELSE crm_sync_status END,
                  crm_sync_attempts=CASE WHEN %s THEN 0 ELSE crm_sync_attempts END,
                  next_crm_sync_at=CASE WHEN %s THEN now() ELSE next_crm_sync_at END,updated_at=now()
                  WHERE lead_id=%s AND nullif(btrim(category_fa),'') IS NULL""",
                  (result.owning_vertical,result.super_category_fa,result.category_fa,result.confidence,
                   result.review_status,json.dumps(payload,ensure_ascii=False,default=str),eligible,eligible,
                   eligible,eligible,eligible,row["lead_id"]))
        print(json.dumps({"applied":len(accepted)},ensure_ascii=False))


if __name__=="__main__":
    main()
