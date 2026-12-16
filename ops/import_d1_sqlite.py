import json, sqlite3, sys
from datetime import datetime, timezone
import psycopg
from main import DB, domain_of, lead_id

src=sqlite3.connect(sys.argv[1]); src.row_factory=sqlite3.Row
sources={}
for r in src.execute('SELECT lead_id,source_id,source_url FROM lead_sources'):
    sources.setdefault(r['lead_id'],[]).append((r['source_id'],r['source_url']))

def n(v):
    try:return float(v) if v not in (None,'') else None
    except:return None
def ts(v): return v or datetime.now(timezone.utc)
rows=src.execute('SELECT * FROM leads'); accepted=0
with psycopg.connect(DB,autocommit=False) as dst:
  for row in rows:
    raw=json.loads(row['payload_json'] or '{}'); d=domain_of(row['domain'] or raw.get('domain'))
    if not d: continue
    lid=lead_id(d)
    actual_lid=dst.execute('''INSERT INTO leads(lead_id,domain,business_name,source_url,validation_status,verification_status,website_status,website_state,checkout_status,owning_vertical,super_category_fa,category_fa,taxonomy_confidence,taxonomy_review_status,priority_score,priority_tier,seo_score,traffic_signal_score,sales_signal_score,data_quality_score,funnel_entry_status,funnel_entry_reason,first_seen_utc,last_seen_utc,checked_at_utc,verified_at_utc,payload)
    VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)
    ON CONFLICT(domain) DO UPDATE SET business_name=COALESCE(NULLIF(EXCLUDED.business_name,''),leads.business_name),validation_status=CASE WHEN leads.validation_status='Pending' THEN EXCLUDED.validation_status ELSE leads.validation_status END,verification_status=COALESCE(leads.verification_status,EXCLUDED.verification_status),website_status=COALESCE(leads.website_status,EXCLUDED.website_status),website_state=CASE WHEN leads.website_state='unknown' THEN EXCLUDED.website_state ELSE leads.website_state END,checkout_status=COALESCE(leads.checkout_status,EXCLUDED.checkout_status),owning_vertical=COALESCE(leads.owning_vertical,EXCLUDED.owning_vertical),super_category_fa=COALESCE(leads.super_category_fa,EXCLUDED.super_category_fa),category_fa=COALESCE(leads.category_fa,EXCLUDED.category_fa),taxonomy_confidence=GREATEST(leads.taxonomy_confidence,EXCLUDED.taxonomy_confidence),priority_score=COALESCE(leads.priority_score,EXCLUDED.priority_score),priority_tier=COALESCE(leads.priority_tier,EXCLUDED.priority_tier),seo_score=COALESCE(leads.seo_score,EXCLUDED.seo_score),traffic_signal_score=COALESCE(leads.traffic_signal_score,EXCLUDED.traffic_signal_score),sales_signal_score=COALESCE(leads.sales_signal_score,EXCLUDED.sales_signal_score),data_quality_score=GREATEST(leads.data_quality_score,EXCLUDED.data_quality_score),funnel_entry_status=CASE WHEN leads.funnel_entry_status='Needs Review' THEN EXCLUDED.funnel_entry_status ELSE leads.funnel_entry_status END,first_seen_utc=LEAST(leads.first_seen_utc,EXCLUDED.first_seen_utc),last_seen_utc=GREATEST(leads.last_seen_utc,EXCLUDED.last_seen_utc),payload=EXCLUDED.payload||leads.payload,updated_at=now() RETURNING lead_id''',
    (lid,d,row['business_name'],raw.get('source_url'),row['validation_status'] or 'Pending',row['verification_status'],row['website_status'],row['website_state'] or 'unknown',row['checkout_status'],row['owning_vertical'] or row['vertical'],row['super_category_fa'],row['category_fa'],int(n(row['taxonomy_confidence']) or 0),row['taxonomy_review_status'] or 'نیازمند بررسی',n(row['priority_score']),row['priority_tier'],n(row['seo_score']),n(row['traffic_signal_score']),n(row['sales_signal_score']),int(n(row['data_quality_score']) or 0),row['funnel_entry_status'] or 'Needs Review',row['funnel_entry_reason'],ts(row['first_seen_utc']),ts(row['last_seen_utc']),row['checked_at_utc'] or None,row['verified_at_utc'] or None,json.dumps(raw,ensure_ascii=False))).fetchone()[0]
    for sid,url in sources.get(row['lead_id'],[]):
      dst.execute('INSERT INTO lead_sources(lead_id,source_id,source_url) VALUES(%s,%s,%s) ON CONFLICT(lead_id,source_id) DO UPDATE SET source_url=COALESCE(EXCLUDED.source_url,lead_sources.source_url),last_seen_utc=now()',(actual_lid,sid,url))
    accepted+=1
    if accepted%1000==0: dst.commit(); print(accepted,flush=True)
  dst.commit()
print(json.dumps({'ok':True,'imported':accepted},ensure_ascii=False))
