import csv
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

import psycopg


BLOCKED_HOSTS = {
    "instagram.com", "t.me", "telegram.com", "telagram.com", "bale.ai", "ble.ir",
    "eitaa.com", "rubika.ir", "roubika.ir", "snapppay.ir", "snapp.ir",
    "localhost", "127.0.0.1",
}
SHARED_SUFFIXES = {
    "snappcloud.io", "liara.run", "github.io", "pages.dev", "workers.dev",
    "web.app", "appspot.com", "herokuapp.com", "vercel.app", "netlify.app",
}
THREE_PART_SUFFIXES = {"co.ir", "ac.ir", "gov.ir", "org.ir", "net.ir", "id.ir", "sch.ir", "co.uk"}


def normalized_domain(value):
    value = (value or "").strip()
    if not value:
        return None
    try:
        parsed = urlparse(value if "://" in value else "https://" + value)
        host = (parsed.hostname or "").strip(".").lower()
        if host.startswith("www."):
            host = host[4:]
        host = host.encode("idna").decode("ascii")
    except Exception:
        return None
    if not host or host in BLOCKED_HOSTS or any(host == x or host.endswith("." + x) for x in BLOCKED_HOSTS | SHARED_SUFFIXES):
        return None
    if host.replace(".", "").isdigit() or "." not in host:
        return None
    parts = host.split(".")
    suffix2 = ".".join(parts[-2:])
    root = ".".join(parts[-3:]) if suffix2 in THREE_PART_SUFFIXES and len(parts) >= 3 else suffix2
    if root in BLOCKED_HOSTS or root in SHARED_SUFFIXES:
        return None
    return root


def main(path):
    path = Path(path)
    domains = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row_number, row in enumerate(csv.DictReader(handle), 2):
            candidates = []
            base = normalized_domain(row.get("base_url"))
            callback = normalized_domain(row.get("callback_url"))
            if base:
                candidates.append((base, "base_url"))
            if callback and callback != base:
                candidates.append((callback, "callback_url"))
            for domain, source in candidates:
                item = domains.setdefault(domain, {
                    "active": False, "merchant_status": "", "online_status": "",
                    "instore_status": "", "social_status": "", "raw_base_url": "",
                    "raw_callback_url": "", "source_rows": 0,
                })
                item["source_rows"] += 1
                item["active"] = item["active"] or row.get("status") == "ACTIVE"
                for key in ("status", "online_status", "instore_status", "social_status"):
                    target = "merchant_status" if key == "status" else key
                    if row.get(key):
                        item[target] = row[key]
                if source == "base_url" and row.get("base_url"):
                    item["raw_base_url"] = row["base_url"][:1000]
                if source == "callback_url" and row.get("callback_url"):
                    item["raw_callback_url"] = row["callback_url"][:1000]

    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        with conn.cursor() as cur:
            for domain, item in domains.items():
                cur.execute("""INSERT INTO contracted_merchants(
                    normalized_domain,active,merchant_status,online_status,instore_status,social_status,
                    raw_base_url,raw_callback_url,source_file,source_rows,last_imported_at)
                  VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now())
                  ON CONFLICT(normalized_domain) DO UPDATE SET
                    active=EXCLUDED.active,merchant_status=EXCLUDED.merchant_status,
                    online_status=EXCLUDED.online_status,instore_status=EXCLUDED.instore_status,
                    social_status=EXCLUDED.social_status,
                    raw_base_url=COALESCE(NULLIF(EXCLUDED.raw_base_url,''),contracted_merchants.raw_base_url),
                    raw_callback_url=COALESCE(NULLIF(EXCLUDED.raw_callback_url,''),contracted_merchants.raw_callback_url),
                    source_file=EXCLUDED.source_file,source_rows=EXCLUDED.source_rows,last_imported_at=now()""",
                    (domain, item["active"], item["merchant_status"], item["online_status"],
                     item["instore_status"], item["social_status"], item["raw_base_url"],
                     item["raw_callback_url"], path.name, item["source_rows"]),
                )
            cur.execute("""UPDATE leads l SET do_not_contact=true,
                do_not_contact_reason='قرارداد فعال در مرجع Venture',
                contract_match_domain=c.normalized_domain,contract_status=c.merchant_status,
                funnel_entry_status='Already Active',funnel_entry_reason='قرارداد فعال؛ از پیگیری فروش خارج شد',
                crm_sync_status='Pending',crm_sync_attempts=0,next_crm_sync_at=now(),updated_at=now()
              FROM contracted_merchants c
              WHERE c.active=true AND l.domain=c.normalized_domain""")
            matched = cur.rowcount
            cur.execute("SELECT count(*) FROM contracted_merchants WHERE active=true")
            active = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM leads WHERE do_not_contact=true")
            excluded = cur.fetchone()[0]
        conn.commit()
    print({"candidate_domains": len(domains), "active_contract_domains": active,
           "matched_in_this_run": matched, "excluded_leads_total": excluded})


if __name__ == "__main__":
    main(sys.argv[1])
