import json
import os
from pathlib import Path

import psycopg


VALID = {"Digital", "Fashion", "FMCG", "Gold", "H&B", "Home", "Services"}


def main():
    taxonomy = json.loads(Path("/app/taxonomy.json").read_text(encoding="utf-8"))["categories"]
    valid_categories = [x["category_fa"] for x in taxonomy]
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        with conn.cursor() as cur:
            corrected = 0
            for item in taxonomy:
                cur.execute("""UPDATE leads SET owning_vertical=%s,super_category_fa=%s,
                    crm_sync_status=CASE WHEN crm_sync_status='Synced' THEN 'Pending' ELSE crm_sync_status END,
                    crm_sync_attempts=CASE WHEN crm_sync_status='Retry' THEN 0 ELSE crm_sync_attempts END,
                    next_crm_sync_at=CASE WHEN crm_sync_status='Retry' THEN now() ELSE next_crm_sync_at END,
                    updated_at=now()
                  WHERE category_fa=%s AND (owning_vertical IS DISTINCT FROM %s OR super_category_fa IS DISTINCT FROM %s)""",
                    (item["owning_vertical"], item["super_category_fa"], item["category_fa"],
                     item["owning_vertical"], item["super_category_fa"]),
                )
                corrected += cur.rowcount
            cur.execute("""UPDATE leads SET owning_vertical=NULL,super_category_fa=NULL,
                validation_status=CASE WHEN do_not_contact THEN validation_status ELSE 'Pending' END,
                verification_status=CASE WHEN do_not_contact THEN verification_status ELSE NULL END,
                next_validation_at=CASE WHEN do_not_contact THEN next_validation_at ELSE now() END,
                crm_sync_status=CASE WHEN crm_sync_status='Retry' THEN 'Pending' ELSE crm_sync_status END,
                crm_sync_attempts=CASE WHEN crm_sync_status='Retry' THEN 0 ELSE crm_sync_attempts END,
                next_crm_sync_at=CASE WHEN crm_sync_status='Retry' THEN now() ELSE next_crm_sync_at END,
                updated_at=now()
              WHERE owning_vertical IS NOT NULL AND owning_vertical<>ALL(%s)""", (list(VALID),))
            reset = cur.rowcount
            cur.execute("""UPDATE leads SET category_fa=NULL,super_category_fa=NULL,
                verification_status=CASE WHEN do_not_contact THEN verification_status ELSE 'Pending' END,
                next_verification_at=CASE WHEN do_not_contact THEN next_verification_at ELSE now() END,
                crm_sync_status=CASE WHEN crm_sync_status='Retry' THEN 'Pending' ELSE crm_sync_status END,
                crm_sync_attempts=CASE WHEN crm_sync_status='Retry' THEN 0 ELSE crm_sync_attempts END,
                next_crm_sync_at=CASE WHEN crm_sync_status='Retry' THEN now() ELSE next_crm_sync_at END,
                updated_at=now()
              WHERE category_fa IS NOT NULL AND category_fa<>ALL(%s)""", (valid_categories,))
            reset_categories = cur.rowcount
            cur.execute("SELECT count(*) FROM leads WHERE owning_vertical IS NOT NULL AND owning_vertical<>ALL(%s)", (list(VALID),))
            invalid_remaining = cur.fetchone()[0]
        conn.commit()
    print({"corrected_from_category": corrected, "reset_invalid_without_mapping": reset,
           "reset_invalid_categories": reset_categories,
           "invalid_remaining": invalid_remaining})


if __name__ == "__main__":
    main()
