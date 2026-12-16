import asyncio, base64, hashlib, hmac, html as html_lib, json, os, re, secrets, socket, time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urljoin, urlparse
from urllib.request import Request as UrlRequest, urlopen

import httpx
import psycopg
from bs4 import BeautifulSoup
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from psycopg.rows import dict_row
from taxonomy_engine import classify_fields

DB = os.environ["DATABASE_URL"]
WORKER_TOKEN = os.environ["WORKER_TOKEN"]
ENABLE_BACKGROUND_PIPELINES = os.environ.get("ENABLE_BACKGROUND_PIPELINES", "false").strip().lower() == "true"
ADMIN_USER = os.environ["ADMIN_USER"]
ADMIN_PASSWORD = os.environ["ADMIN_PASSWORD"]
CRM_BASE_URL = os.environ.get("CRM_BASE_URL", "").rstrip('/')
CRM_SITE_HOST = os.environ.get("CRM_SITE_HOST", "")
CRM_API_KEY = os.environ.get("CRM_API_KEY", "")
CRM_API_SECRET = os.environ.get("CRM_API_SECRET", "")
try:
    CRM_VERTICAL_OWNERS = json.loads(os.environ.get("CRM_VERTICAL_OWNERS", "{}"))
except json.JSONDecodeError:
    CRM_VERTICAL_OWNERS = {}
CRM_LEGACY_CENTRAL_REVIEW_OWNER = os.environ.get("CRM_LEGACY_CENTRAL_REVIEW_OWNER", "").strip()
CRM_UNCLASSIFIED_OWNER = os.environ.get("CRM_UNCLASSIFIED_OWNER", "").strip()
if CRM_UNCLASSIFIED_OWNER.lower() == CRM_LEGACY_CENTRAL_REVIEW_OWNER:
    CRM_UNCLASSIFIED_OWNER = ""
security = HTTPBasic()
HTTP_TIMEOUT = httpx.Timeout(20, connect=10)
TAXONOMY = json.loads(Path('/app/taxonomy.json').read_text(encoding='utf-8')).get('categories', []) if Path('/app/taxonomy.json').exists() else []
TAXONOMY_BY_CATEGORY = {x['category_fa']: x for x in TAXONOMY}
VALID_VERTICALS = {'Digital','Fashion','FMCG','Gold','H&B','Home','Services'}
VALID_SUPER_CATEGORIES = {x['super_category_fa'] for x in TAXONOMY}
EXTRA = {
 'گوشی موبایل':['موبایل','گوشی','اسمارت فون'],'لپ‌تاپ و تبلت':['لپ تاپ','لپ‌تاپ','تبلت','مک بوک'],
 'رایانه، قطعات و نمایشگر':['کامپیوتر','مانیتور','پردازنده','کارت گرافیک','مادربرد'],'پوشاک':['لباس','مانتو','شلوار','پیراهن'],
 'کفش':['کفش','کتانی','صندل'],'تنقلات و شیرینی':['شیرینی','شکلات','آجیل'],'نوشیدنی‌ها':['قهوه','چای','آبمیوه'],
 'طلا و جواهر':['طلا','جواهر','زیورآلات'],'عطر و رایحه':['عطر','ادکلن'],'مراقبت پوست':['ضد آفتاب','سرم پوستی'],
 'خانه و آشپزخانه':['آشپزخانه','ظروف','دکور','مبلمان'],'لوازم خانگی و الکترونیکی':['یخچال','تلویزیون','لباسشویی'],
 'محصولات خودرو و موتورسیکلت':['لوازم خودرو','قطعات خودرو','یدکی'],'کتاب، اسباب‌بازی و سرگرمی':['کتاب','اسباب بازی','بازی فکری'],
 'آموزش و مهارت‌آموزی':['آموزش','دوره','کلاس'],'خدمات فناوری':['نرم افزار','طراحی سایت','هاست'],
 'خدمات سلامت و پزشکی':['پزشک','کلینیک','درمان'],'خدمات غذا و پذیرایی':['رستوران','کافه','کترینگ'],'سفر و گردشگری':['تور','هتل','پرواز']}
PIPELINE_STATE = {}

def clean_display_text(value, limit=None):
    """Normalize source text before it reaches PostgreSQL or the CRM UI."""
    text=html_lib.unescape(str(value or ''))
    text=BeautifulSoup(text,'html.parser').get_text(' ',strip=True)
    text=re.sub(r'[\u200e\u200f\u202a-\u202e\u2066-\u2069]','',text)
    text=re.sub(r'\s+',' ',text).strip()
    return text[:limit] if limit else text

def pipeline_mark(name, **values):
    PIPELINE_STATE[name] = {**PIPELINE_STATE.get(name, {}), **values, 'updated_at': now().isoformat()}

async def supervise(name, factory):
    """Keep a background pipeline alive and expose its state via /health."""
    while True:
        try:
            pipeline_mark(name, status='running', error=None)
            await factory()
            pipeline_mark(name, status='stopped', error='loop returned unexpectedly')
        except asyncio.CancelledError:
            pipeline_mark(name, status='cancelled')
            raise
        except Exception as exc:
            pipeline_mark(name, status='restarting', error=f'{type(exc).__name__}: {exc}'[:500])
            print(name, 'supervisor restart', repr(exc), flush=True)
        await asyncio.sleep(15)

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads(
 lead_id text PRIMARY KEY, domain text UNIQUE NOT NULL, business_name text, source_url text,
 validation_status text NOT NULL DEFAULT 'Pending', verification_status text,
 website_status text, website_state text NOT NULL DEFAULT 'unknown', checkout_status text,
 owning_vertical text, super_category_fa text, category_fa text, taxonomy_confidence int DEFAULT 0,
 taxonomy_review_status text DEFAULT 'نیازمند بررسی', priority_score real, priority_tier text,
 seo_score real, traffic_signal_score real, sales_signal_score real, data_quality_score int DEFAULT 0,
 funnel_entry_status text DEFAULT 'Needs Review', funnel_entry_reason text,
 first_seen_utc timestamptz DEFAULT now(), last_seen_utc timestamptz DEFAULT now(),
 checked_at_utc timestamptz, verified_at_utc timestamptz, next_validation_at timestamptz,
 next_verification_at timestamptz, payload jsonb NOT NULL DEFAULT '{}'::jsonb, updated_at timestamptz DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_leads_validation ON leads(validation_status,next_validation_at,first_seen_utc);
CREATE INDEX IF NOT EXISTS ix_leads_verification ON leads(validation_status,verification_status,next_verification_at);
CREATE INDEX IF NOT EXISTS ix_leads_priority ON leads(priority_tier,priority_score DESC);
CREATE INDEX IF NOT EXISTS ix_leads_updated ON leads(updated_at DESC);
CREATE TABLE IF NOT EXISTS lead_sources(lead_id text REFERENCES leads ON DELETE CASCADE,source_id text,source_url text,first_seen_utc timestamptz DEFAULT now(),last_seen_utc timestamptz DEFAULT now(),PRIMARY KEY(lead_id,source_id));
CREATE TABLE IF NOT EXISTS ssu_applications(
 source_tab text NOT NULL, request_id text NOT NULL, lead_id text REFERENCES leads ON DELETE SET NULL,
 domain text, source_row int, created_at_raw text, updated_at_raw text, application_status text,
 required_editing_reason text, cancel_reason text, sales_target_status text NOT NULL DEFAULT 'Needs Review',
 sales_target_reason text, row_hash text NOT NULL, raw_data jsonb NOT NULL,
 first_seen_utc timestamptz DEFAULT now(), last_seen_utc timestamptz DEFAULT now(), updated_at timestamptz DEFAULT now(),
 PRIMARY KEY(source_tab,request_id)
);
CREATE INDEX IF NOT EXISTS ix_ssu_app_lead ON ssu_applications(lead_id);
CREATE INDEX IF NOT EXISTS ix_ssu_app_target ON ssu_applications(sales_target_status,application_status);
CREATE INDEX IF NOT EXISTS ix_ssu_app_updated ON ssu_applications(updated_at DESC);
ALTER TABLE ssu_applications ADD COLUMN IF NOT EXISTS status_changed_at timestamptz;
ALTER TABLE ssu_applications ADD COLUMN IF NOT EXISTS source_created_at timestamptz;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS contact_phone text;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS contact_email text;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS province text;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS city text;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS website_infra text;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS ssu_sales_target_status text;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS ssu_latest_status text;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS ssu_latest_request_id text;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS crm_sync_status text NOT NULL DEFAULT 'Pending';
ALTER TABLE leads ADD COLUMN IF NOT EXISTS crm_lead_name text;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS crm_synced_at timestamptz;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS crm_sync_attempts int NOT NULL DEFAULT 0;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS next_crm_sync_at timestamptz;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS crm_sync_error text;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS crm_review_action text;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS crm_review_action_at timestamptz;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS do_not_contact boolean NOT NULL DEFAULT false;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS do_not_contact_reason text;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS contract_match_domain text;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS contract_status text;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS purchase_flow_stage text;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS purchase_flow_score int;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS purchase_flow_confidence text;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS purchase_flow_issues text;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS verification_refresh_needed boolean NOT NULL DEFAULT false;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS verification_model_version text;
CREATE INDEX IF NOT EXISTS ix_leads_crm_sync ON leads(funnel_entry_status,crm_sync_status,next_crm_sync_at);
CREATE INDEX IF NOT EXISTS ix_leads_do_not_contact ON leads(do_not_contact,contract_status);
CREATE INDEX IF NOT EXISTS ix_leads_validation_actionable ON leads(first_seen_utc)
  WHERE do_not_contact=false AND validation_status='Pending';
CREATE INDEX IF NOT EXISTS ix_leads_verification_actionable ON leads(first_seen_utc)
  WHERE do_not_contact=false AND validation_status IN('Valid','Review')
    AND (verification_status IS NULL OR verification_status IN('','Pending','Retry'));
CREATE INDEX IF NOT EXISTS ix_leads_verification_refresh ON leads(priority_score DESC NULLS LAST,first_seen_utc)
  WHERE do_not_contact=false AND verification_refresh_needed=true;
CREATE INDEX IF NOT EXISTS ix_leads_crm_actionable ON leads(priority_score DESC NULLS LAST,updated_at)
  WHERE (funnel_entry_status='Ready' OR do_not_contact=true)
    AND crm_sync_status IN('Pending','Retry');
CREATE INDEX IF NOT EXISTS ix_leads_crm_refresh ON leads(priority_score DESC NULLS LAST,updated_at)
  WHERE crm_lead_name IS NOT NULL;
CREATE TABLE IF NOT EXISTS contracted_merchants(
 normalized_domain text PRIMARY KEY, active boolean NOT NULL DEFAULT false,
 merchant_status text, online_status text, instore_status text, social_status text,
 raw_base_url text, raw_callback_url text, source_file text, source_rows int NOT NULL DEFAULT 1,
 first_imported_at timestamptz NOT NULL DEFAULT now(), last_imported_at timestamptz NOT NULL DEFAULT now()
);
CREATE OR REPLACE FUNCTION apply_contract_exclusion() RETURNS trigger AS $$
DECLARE contract_row contracted_merchants%ROWTYPE;
BEGIN
  SELECT * INTO contract_row FROM contracted_merchants
  WHERE normalized_domain=NEW.domain AND active=true;
  IF FOUND THEN
    NEW.do_not_contact=true;
    NEW.do_not_contact_reason='قرارداد فعال در مرجع Venture';
    NEW.contract_match_domain=contract_row.normalized_domain;
    NEW.contract_status=contract_row.merchant_status;
    NEW.funnel_entry_status='Already Active';
    NEW.funnel_entry_reason='قرارداد فعال؛ از پیگیری فروش خارج شد';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS trg_apply_contract_exclusion ON leads;
CREATE TRIGGER trg_apply_contract_exclusion BEFORE INSERT OR UPDATE OF domain ON leads
FOR EACH ROW EXECUTE FUNCTION apply_contract_exclusion();
CREATE TABLE IF NOT EXISTS source_state(source_id text PRIMARY KEY,cursor_value bigint DEFAULT 0,lease_owner text,lease_until timestamptz,next_run_at timestamptz DEFAULT now(),last_status text,last_message text,processed_total bigint DEFAULT 0,failures int DEFAULT 0,updated_at timestamptz DEFAULT now());
ALTER TABLE source_state ADD COLUMN IF NOT EXISTS start_cursor bigint DEFAULT 0;
ALTER TABLE source_state ADD COLUMN IF NOT EXISTS target_cursor bigint;
ALTER TABLE source_state ADD COLUMN IF NOT EXISTS probed_total bigint DEFAULT 0;
ALTER TABLE source_state ADD COLUMN IF NOT EXISTS matched_total bigint DEFAULT 0;
ALTER TABLE source_state ADD COLUMN IF NOT EXISTS new_total bigint DEFAULT 0;
ALTER TABLE source_state ADD COLUMN IF NOT EXISTS duplicate_total bigint DEFAULT 0;
ALTER TABLE source_state ADD COLUMN IF NOT EXISTS last_range_start bigint;
ALTER TABLE source_state ADD COLUMN IF NOT EXISTS last_range_end bigint;
ALTER TABLE source_state ADD COLUMN IF NOT EXISTS last_success_at timestamptz;
ALTER TABLE source_state ADD COLUMN IF NOT EXISTS cycle_count bigint DEFAULT 0;
ALTER TABLE source_state ADD COLUMN IF NOT EXISTS last_completed_at timestamptz;
CREATE TABLE IF NOT EXISTS job_runs(run_id bigserial PRIMARY KEY,job_name text,worker_id text,started_at timestamptz DEFAULT now(),finished_at timestamptz,status text,processed int DEFAULT 0,error_count int DEFAULT 0,details jsonb DEFAULT '{}'::jsonb);
CREATE TABLE IF NOT EXISTS system_state(key text PRIMARY KEY,value jsonb NOT NULL,updated_at timestamptz DEFAULT now());
CREATE TABLE IF NOT EXISTS notifications(
 notification_id bigserial PRIMARY KEY,severity text NOT NULL,title text NOT NULL,message text NOT NULL,
 fingerprint text NOT NULL,status text NOT NULL DEFAULT 'open',occurrences int NOT NULL DEFAULT 1,
 first_seen_at timestamptz NOT NULL DEFAULT now(),last_seen_at timestamptz NOT NULL DEFAULT now(),resolved_at timestamptz,
 metadata jsonb NOT NULL DEFAULT '{}'::jsonb,UNIQUE(fingerprint,status)
);
CREATE INDEX IF NOT EXISTS ix_job_runs_job_started ON job_runs(job_name,started_at DESC);
CREATE INDEX IF NOT EXISTS ix_job_runs_status_started ON job_runs(status,started_at DESC);
CREATE INDEX IF NOT EXISTS ix_notifications_status_seen ON notifications(status,last_seen_at DESC);
CREATE INDEX IF NOT EXISTS ix_notifications_open ON notifications(status,severity,last_seen_at DESC);
CREATE TABLE IF NOT EXISTS worker_usage(
 day date NOT NULL,worker_id text NOT NULL,account_id text NOT NULL,invocations bigint DEFAULT 0,
 external_subrequests bigint DEFAULT 0,pages_probed bigint DEFAULT 0,leads_found bigint DEFAULT 0,
 errors bigint DEFAULT 0,last_seen timestamptz DEFAULT now(),PRIMARY KEY(day,worker_id)
);
INSERT INTO source_state(source_id,cursor_value) VALUES('torob_shop_ids',1),('digipay_stores',0),('mori_assistants',0),('emalls_shops',0),('ssu',0) ON CONFLICT DO NOTHING;
UPDATE source_state SET start_cursor=1,target_cursor=600000 WHERE source_id='torob_shop_ids' AND target_cursor IS NULL;
UPDATE source_state SET start_cursor=0,target_cursor=500 WHERE source_id='digipay_stores' AND target_cursor IS NULL;
UPDATE source_state SET target_cursor=2000 WHERE source_id='digipay_stores' AND target_cursor<2000;
UPDATE source_state SET start_cursor=0,target_cursor=1264 WHERE source_id='mori_assistants' AND target_cursor IS NULL;
UPDATE source_state SET start_cursor=0,target_cursor=76752 WHERE source_id='emalls_shops' AND target_cursor IS NULL;
"""

def conn(): return psycopg.connect(DB, row_factory=dict_row, autocommit=True)
def now(): return datetime.now(timezone.utc)
def domain_of(v):
    v=(v or '').strip().lower()
    if not v: return ''
    if '://' not in v: v='https://'+v
    try:
        host=(urlparse(v).hostname or '').lower().removeprefix('www.')
        blocked=('torob.ir','torob.com','mydigipay.com','localhost')
        if not re.fullmatch(r'(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}',host): return ''
        if any(host==x or host.endswith('.'+x) for x in blocked): return ''
        return host
    except Exception: return ''
def lead_id(domain): return hashlib.sha256(domain.encode()).hexdigest()[:24]
def raw_pick(raw,*names):
    normalized={str(k).strip().lower().replace('\ufeff',''):v for k,v in raw.items()}
    for name in names:
        value=normalized.get(str(name).strip().lower())
        if value is not None and str(value).strip(): return str(value).strip()
    return ''
def fa_digits(value):
    return str(value or '').translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩','01234567890123456789'))
def jalali_to_gregorian(jy,jm,jd):
    jy+=1595; days=-355668+365*jy+(jy//33)*8+((jy%33+3)//4)+jd+(jm-1)*31-(jm//7)*(jm-7)
    gy=400*(days//146097); days%=146097
    if days>36524:
        gy+=100*((days-1)//36524); days=(days-1)%36524
        if days>=365: days+=1
    gy+=4*(days//1461); days%=1461
    if days>365: gy+=(days-1)//365; days=(days-1)%365
    gd=days+1; leap=gy%4==0 and (gy%100!=0 or gy%400==0)
    months=[31,29 if leap else 28,31,30,31,30,31,31,30,31,30,31]; gm=1
    for size in months:
        if gd<=size: break
        gd-=size; gm+=1
    return datetime(gy,gm,gd,tzinfo=timezone.utc)
def parse_source_date(value,source_tab):
    text=fa_digits(value).strip()
    if not text:return None
    try:
        parts=[int(x) for x in re.findall(r'\d+',text)[:3]]
        if len(parts)<3:return None
        if 1300<=parts[0]<1600:return jalali_to_gregorian(*parts)
        if parts[0]>1900:return datetime(parts[0],parts[1],parts[2],tzinfo=timezone.utc)
        return datetime(parts[2],parts[0],parts[1],tzinfo=timezone.utc)
    except Exception:return None
def ssu_target(source_tab,status,status_changed_at=None,required_reason='',cancel_reason=''):
    s=(status or '').strip().upper(); reason=(required_reason or cancel_reason or '').strip()
    age_days=(now()-status_changed_at).days if status_changed_at else None
    if source_tab=='NBO':
        if s in {'COMPLETED','ACTIVATING','PENDING_ACTIVATION','COMMERCIAL_APPROVED','COMMERCIAL_IN_PROGRESS'}:
            return 'Suppressed - Contract Flow','پذیرنده دارای قرارداد، تایید تجاری یا در حال فعال‌سازی است'
        if 'DUPLICATE' in (cancel_reason or '').upper(): return 'Suppressed - Duplicate','درخواست تکراری است'
    else:
        if any(x in status for x in ('اتمام فعال سازی','ثبت نام انجام شده','درحال فعال سازی')):
            return 'Suppressed - Contract Flow','پذیرنده فعال شده یا در حال فعال‌سازی است'
    if age_days is not None and age_days>=14:return 'Eligible - 14d Stalled',reason or f'{age_days} روز بدون تغییر وضعیت'
    if age_days is None:return 'Needs Review - Missing Date',reason or 'تاریخ آخرین تغییر وضعیت موجود نیست'
    return 'Waiting - 14d',f'{age_days} روز از آخرین تغییر گذشته است؛ حداقل ۱۴ روز لازم است'
def auth_worker(req: Request):
    got=req.headers.get('authorization','').removeprefix('Bearer ').strip()
    if not got or not hmac.compare_digest(got,WORKER_TOKEN): raise HTTPException(401,'unauthorized')
def auth_admin(c: HTTPBasicCredentials=Depends(security)):
    if not (hmac.compare_digest(c.username,ADMIN_USER) and hmac.compare_digest(c.password,ADMIN_PASSWORD)): raise HTTPException(401,'invalid credentials',headers={'WWW-Authenticate':'Basic'})

async def init_db():
    for _ in range(30):
        try:
            with conn() as c: c.execute(SCHEMA)
            return
        except Exception: await asyncio.sleep(2)
    raise RuntimeError('database unavailable')

def backfill_ssu_rules():
    with conn() as c:
        rows=c.execute("SELECT source_tab,request_id,application_status,required_editing_reason,cancel_reason,created_at_raw,updated_at_raw FROM ssu_applications").fetchall()
        updates=[]
        for row in rows:
            changed=parse_source_date(row['updated_at_raw'],row['source_tab']); created=parse_source_date(row['created_at_raw'],row['source_tab'])
            target,reason=ssu_target(row['source_tab'],row['application_status'],changed,row['required_editing_reason'],row['cancel_reason'])
            updates.append((created,changed,target,reason,row['source_tab'],row['request_id']))
        for start in range(0,len(updates),2000):
            with c.transaction(),c.cursor() as cur: cur.executemany("UPDATE ssu_applications SET source_created_at=%s,status_changed_at=%s,sales_target_status=%s,sales_target_reason=%s WHERE source_tab=%s AND request_id=%s",updates[start:start+2000])
        c.execute("""UPDATE leads l SET ssu_sales_target_status=x.target_status FROM (SELECT lead_id,CASE
          WHEN bool_or(sales_target_status='Suppressed - Contract Flow') THEN 'Suppressed - Contract Flow'
          WHEN bool_or(sales_target_status='Suppressed - Duplicate') THEN 'Suppressed - Duplicate'
          WHEN bool_or(sales_target_status='Eligible - 14d Stalled') THEN 'Eligible - 14d Stalled'
          WHEN bool_or(sales_target_status='Waiting - 14d') THEN 'Waiting - 14d' ELSE 'Needs Review - Missing Date' END target_status
          FROM ssu_applications WHERE lead_id IS NOT NULL GROUP BY lead_id) x WHERE l.lead_id=x.lead_id""")
        c.execute("""UPDATE leads l SET first_seen_utc=x.created_at FROM (SELECT a.lead_id,min(a.source_created_at) created_at
          FROM ssu_applications a WHERE a.lead_id IS NOT NULL AND a.source_created_at IS NOT NULL
          AND NOT EXISTS(SELECT 1 FROM lead_sources s WHERE s.lead_id=a.lead_id AND s.source_id<>'ssu') GROUP BY a.lead_id) x
          WHERE l.lead_id=x.lead_id""")
        c.execute("INSERT INTO system_state(key,value) VALUES('ssu_rules_v2',%s::jsonb) ON CONFLICT(key) DO UPDATE SET value=EXCLUDED.value,updated_at=now()",(json.dumps({'completed_at':now().isoformat(),'records':len(updates)}),))
    return len(updates)

def upsert_notification(c,severity,title,message,fingerprint,metadata=None):
    c.execute("""INSERT INTO notifications(severity,title,message,fingerprint,metadata) VALUES(%s,%s,%s,%s,%s::jsonb)
      ON CONFLICT(fingerprint,status) DO UPDATE SET severity=EXCLUDED.severity,title=EXCLUDED.title,message=EXCLUDED.message,
      occurrences=notifications.occurrences+1,last_seen_at=now(),metadata=EXCLUDED.metadata""",
      (severity,title,message,fingerprint,json.dumps(metadata or {},ensure_ascii=False,default=str)))

async def monitor_loop():
    while True:
        try:
            with conn() as c,c.transaction():
                failures=c.execute("""SELECT job_name,coalesce(details->>'source',worker_id,'unknown') component,
                  count(*) failures,max(finished_at) last_failure FROM job_runs
                  WHERE status IN('error','partial') AND error_count>0 AND started_at>=now()-interval '30 minutes'
                  GROUP BY 1,2 HAVING count(*)>=3""").fetchall()
                for x in failures:
                    recovered=c.execute("""SELECT max(finished_at) t FROM job_runs
                      WHERE job_name=%s AND status='ok' AND error_count=0 AND processed>0
                        AND coalesce(details->>'source',worker_id,'unknown')=%s""",
                      (x['job_name'],x['component'])).fetchone()['t']
                    if recovered and recovered>x['last_failure']:
                        fp=f"repeated:{x['job_name']}:{x['component']}"
                        c.execute("DELETE FROM notifications WHERE fingerprint=%s AND status='resolved'",(fp,))
                        c.execute("UPDATE notifications SET status='resolved',resolved_at=now() WHERE fingerprint=%s AND status='open'",(fp,))
                        continue
                    fp=f"repeated:{x['job_name']}:{x['component']}"
                    upsert_notification(c,'critical','شکست تکرارشونده',f"{x['component']} در مرحله {x['job_name']} طی ۳۰ دقیقه {x['failures']} بار خطا داشته است.",fp,x)
                stale=c.execute("SELECT source_id,last_status,last_success_at,updated_at FROM source_state WHERE last_status='leased' AND lease_until<now()-interval '10 minutes'").fetchall()
                for x in stale: upsert_notification(c,'critical','پردازش متوقف مانده',f"Lease منبع {x['source_id']} منقضی شده و آزاد نشده است.",f"stale:{x['source_id']}",x)
                stage_backlogs=c.execute("""SELECT
                  count(*) FILTER(WHERE do_not_contact=false AND validation_status='Pending' AND (next_validation_at IS NULL OR next_validation_at<=now())) validate,
                  count(*) FILTER(WHERE do_not_contact=false AND validation_status IN('Valid','Review') AND ((verification_status IS NULL OR verification_status IN('','Pending','Retry')) OR verification_refresh_needed=true) AND (next_verification_at IS NULL OR next_verification_at<=now())) verify,
                  count(*) FILTER(WHERE (funnel_entry_status='Ready' OR do_not_contact=true OR crm_lead_name IS NOT NULL)
                    AND (crm_sync_status IN('Pending','Retry') OR crm_synced_at IS NULL OR crm_synced_at<updated_at)
                    AND crm_sync_attempts<10 AND (next_crm_sync_at IS NULL OR next_crm_sync_at<=now())) crm_sync
                  FROM leads""").fetchone()
                for stage in ('validate','verify','crm_sync'):
                    backlog=int(stage_backlogs[stage] or 0)
                    if not backlog: continue
                    last=c.execute("SELECT max(finished_at) t FROM job_runs WHERE job_name=%s AND status IN('ok','partial') AND processed>0",(stage,)).fetchone()['t']
                    if not last or last<now()-timedelta(minutes=30):
                        upsert_notification(c,'critical','صف پردازش متوقف شده',f'صف {stage} دارای {backlog} رکورد است اما بیش از ۳۰ دقیقه خروجی موفق نداشته است.',f'stalled:{stage}',{'backlog':backlog,'last_success':last})
                inactive=c.execute("""SELECT source_id,last_success_at,last_status FROM source_state
                  WHERE source_id IN('emalls_shops','mori_assistants','ssu')
                    AND last_status NOT IN('backoff','paused_policy')
                    AND (last_success_at IS NULL OR last_success_at<now()-interval '30 hours')""").fetchall()
                for x in inactive:
                    upsert_notification(c,'warning','منبع به‌روز نشده',f"منبع {x['source_id']} بیش از ۳۰ ساعت خروجی موفق نداشته است.",f"source_inactive:{x['source_id']}",x)
                # The legacy schema permits only one row for each
                # (fingerprint,status). Remove an older resolved copy first so
                # resolving a newer occurrence cannot abort the monitor loop.
                c.execute("""DELETE FROM notifications old USING notifications fresh
                  WHERE old.fingerprint=fresh.fingerprint AND old.status='resolved' AND fresh.status='open' AND
                  ((fresh.fingerprint LIKE 'repeated:%' AND fresh.last_seen_at<now()-interval '45 minutes') OR
                   (fresh.fingerprint LIKE 'stale:%' AND fresh.last_seen_at<now()-interval '30 minutes') OR
                   (fresh.fingerprint LIKE 'stalled:%' AND fresh.last_seen_at<now()-interval '45 minutes') OR
                   (fresh.fingerprint LIKE 'source_inactive:%' AND fresh.last_seen_at<now()-interval '45 minutes'))""")
                c.execute("""UPDATE notifications SET status='resolved',resolved_at=now() WHERE status='open' AND
                  ((fingerprint LIKE 'repeated:%' AND last_seen_at<now()-interval '45 minutes') OR
                   (fingerprint LIKE 'stale:%' AND last_seen_at<now()-interval '30 minutes') OR
                   (fingerprint LIKE 'stalled:%' AND last_seen_at<now()-interval '45 minutes') OR
                   (fingerprint LIKE 'source_inactive:%' AND last_seen_at<now()-interval '45 minutes'))""")
                c.execute("DELETE FROM job_runs WHERE started_at<now()-interval '90 days'")
                c.execute("DELETE FROM notifications WHERE status='resolved' AND resolved_at<now()-interval '30 days'")
        except Exception as e: print('monitor loop error',repr(e),flush=True)
        await asyncio.sleep(300)

async def crm_sync_loop():
    """Push only pre-funnel-ready leads to CRM; progress is checkpointed per lead."""
    if not all((CRM_BASE_URL,CRM_SITE_HOST,CRM_API_KEY,CRM_API_SECRET)):
        print('crm sync disabled: credentials are not configured',flush=True)
        return
    headers={'Authorization':f'token {CRM_API_KEY}:{CRM_API_SECRET}','Host':CRM_SITE_HOST,'Content-Type':'application/json'}
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT,headers=headers) as client:
        while True:
            pipeline_mark('crm_sync', status='selecting')
            started=now(); processed=errors=0; rows=[]
            try:
                with conn() as c:
                    rows=c.execute("""WITH picked AS (
                        SELECT * FROM leads l
                        WHERE (((l.funnel_entry_status='Ready' OR l.do_not_contact=true)
                                AND l.crm_sync_status IN('Pending','Retry')
                                AND l.crm_sync_attempts<10
                                AND (l.next_crm_sync_at IS NULL OR l.next_crm_sync_at<=now()))
                               OR (l.crm_lead_name IS NOT NULL
                                   AND (l.crm_synced_at IS NULL OR l.crm_synced_at<l.updated_at)
                                   AND l.crm_sync_attempts<10
                                   AND (l.next_crm_sync_at IS NULL OR l.next_crm_sync_at<=now())))
                        ORDER BY (l.category_fa IS NULL) DESC,l.priority_score DESC NULLS LAST,l.updated_at LIMIT 40
                      )
                      SELECT p.*,
                        coalesce((SELECT string_agg(DISTINCT s.source_id,', ')
                                  FROM lead_sources s WHERE s.lead_id=p.lead_id),'') sources
                      FROM picked p ORDER BY (p.category_fa IS NULL) DESC,p.priority_score DESC NULLS LAST,p.updated_at""").fetchall()
                for row in rows:
                    name=clean_display_text(row.get('business_name') or row['domain'],140)
                    raw=row.get('payload') or {}
                    def crm_dt(value):
                        if not value: return None
                        if isinstance(value,datetime):
                            if value.tzinfo: value=value.astimezone(timezone.utc).replace(tzinfo=None)
                            return value.strftime('%Y-%m-%d %H:%M:%S')
                        return str(value).replace('T',' ')[:19]
                    def text_value(value):
                        if value is None: return ''
                        if isinstance(value,(list,tuple,set)): return ' | '.join(str(x) for x in value if x)
                        if isinstance(value,dict): return json.dumps(value,ensure_ascii=False)
                        return str(value)
                    def crm_phone(value):
                        if not value: return ''
                        # Sources may mix Persian and Arabic-Indic numerals. Frappe's
                        # phone validator accepts ASCII digits only, so normalize both
                        # alphabets before applying the Iranian number rules.
                        value=str(value).translate(str.maketrans(
                            '۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩',
                            '01234567890123456789',
                        ))
                        digits=re.sub(r'\D','',value)
                        if digits.startswith('0098'): digits=digits[2:]
                        if digits.startswith('09') and len(digits)==11: return '+98'+digits[1:]
                        if digits.startswith('9') and len(digits)==10: return '+98'+digits
                        if digits.startswith('98') and len(digits)==12: return '+'+digits
                        if digits.startswith('0') and 10<=len(digits)<=11: return '+98'+digits[1:]
                        return digits if 8<=len(digits)<=13 else ''
                    def crm_email(value):
                        value=(value or '').strip()
                        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._%+\-]*@[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?)+',value): return ''
                        local,domain=value.rsplit('@',1)
                        if local.startswith('.') or local.endswith('.') or '..' in local or '..' in domain: return ''
                        return value
                    def crm_short(value, limit=120):
                        return text_value(value)[:limit]
                    def crm_checkout(value):
                        value=(value or '').strip()
                        return {'قابل دسترسی':'فعال و قابل تکمیل','مشاهده نشد':'پیدا نشد'}.get(value,value if value in {'فعال و قابل تکمیل','فعال اما ناقص','فقط استعلام یا تماس','غیرفعال','پیدا نشد','نامشخص'} else 'نامشخص')
                    def crm_purchase_stage(value):
                        value=(value or '').strip()
                        return {'محصول':'صفحه محصول','سبد خرید':'مشاهده سبد','تسویه‌حساب':'ورود به پرداخت','صفحه اصلی':'مسیر خرید پیدا نشد'}.get(value,value if value in {'صفحه محصول','افزودن به سبد','مشاهده سبد','ثبت اطلاعات خریدار','انتخاب ارسال','انتخاب درگاه','ورود به پرداخت','تکمیل سفارش','مسیر خرید پیدا نشد','نامشخص'} else 'نامشخص')
                    def crm_network(value):
                        value=(value or '').strip()
                        if not value:return 'نامشخص'
                        if 'موفق' in value:return 'قابل دسترسی'
                        if 'ایران' in value:return 'فقط از ایران'
                        if 'عدم دسترسی' in value or 'HTTP' in value:return 'عدم دسترسی'
                        return value if value in {'قابل دسترسی','فقط از ایران','فقط از خارج ایران','عدم دسترسی','نامشخص'} else 'نامشخص'
                    def crm_enamad(value):
                        value=text_value(value).strip()
                        if not value:return 'نامشخص'
                        if value in {'معتبر','منقضی','تعلیق یا ابطال','یافت نشد','نیازمند بررسی','نامشخص'}:return value
                        return 'نیازمند بررسی' if ('مشاهده' in value and 'نشد' not in value) else 'یافت نشد'
                    def crm_int(value, default=0):
                        try: return int(round(float(value)))
                        except (TypeError,ValueError): return default
                    def crm_score(value, default=0):
                        return max(0,min(100,crm_int(value,default)))
                    taxonomy_item=TAXONOMY_BY_CATEGORY.get(row.get('category_fa') or '')
                    crm_vertical=(taxonomy_item or {}).get('owning_vertical') or (row.get('owning_vertical') if row.get('owning_vertical') in VALID_VERTICALS else '')
                    crm_super_category=(taxonomy_item or {}).get('super_category_fa') or (row.get('super_category_fa') if row.get('super_category_fa') in VALID_SUPER_CATEGORIES else '')
                    crm_category=row.get('category_fa') if row.get('category_fa') in TAXONOMY_BY_CATEGORY else ''
                    payload={'doctype':'CRM Lead','first_name':name,'lead_name':name,'organization':name,
                      'website':f"https://{row['domain']}",'email':crm_email(row.get('contact_email')),
                      'mobile_no':crm_phone(row.get('contact_phone')),
                      'lead_score':crm_score(row.get('priority_score')),
                      'lead_temperature':'Hot' if row.get('priority_tier')=='P1' else ('Warm' if row.get('priority_tier')=='P2' else 'Cold'),
                      'custom_leadops_id':row['lead_id'],'custom_intake_requested':0,'custom_owning_vertical':crm_vertical,
                      'custom_super_category_fa':crm_super_category,'custom_category_fa':crm_category,
                      'custom_priority_tier':row.get('priority_tier') or '','custom_validation_status':row.get('validation_status') or '',
                      'custom_verification_status':row.get('verification_status') or '','custom_sources':row.get('sources') or '',
                      'custom_seo_score':crm_score(row.get('seo_score')),'custom_traffic_score':crm_score(row.get('traffic_signal_score')),
                      'custom_sales_score':crm_score(row.get('sales_signal_score')),'custom_ssu_target_status':row.get('ssu_sales_target_status') or '',
                      'custom_source_url':row.get('source_url') or '','custom_website_status':crm_short(row.get('website_status')),
                      'custom_website_state':{'up':'فعال','down':'غیرفعال','unknown':'نامشخص'}.get(row.get('website_state'),'نامشخص'),'custom_checkout_status':crm_checkout(row.get('checkout_status')),
                      'custom_purchase_flow_stage':crm_purchase_stage(row.get('purchase_flow_stage')),
                      'custom_purchase_flow_score':crm_score(row.get('purchase_flow_score')),
                      'custom_purchase_flow_confidence':row.get('purchase_flow_confidence') or '',
                      'custom_purchase_flow_issues':row.get('purchase_flow_issues') or '',
                      'custom_verification_model_version':row.get('verification_model_version') or raw.get('verification_model_version') or '',
                      'custom_verification_evidence':crm_short(' | '.join([
                        f"HTTP {raw.get('verification_facts',{}).get('http_status','—')}",
                        f"لینک داخلی {raw.get('internal_link_count',0)}", f"محصول {raw.get('product_link_count',0)}",
                        f"Sitemap {raw.get('sitemap_url_count',0)}", f"قیمت {raw.get('verification_facts',{}).get('price_signal_count',0)}",
                        f"سبد {'بله' if raw.get('verification_facts',{}).get('cart_detected') else 'خیر'}",
                        f"تسویه {'بله' if raw.get('verification_facts',{}).get('checkout_detected') else 'خیر'}"
                      ]),500),
                      'custom_network_access_status':crm_network(raw.get('network_access_status')),
                      'custom_internal_link_count':crm_int(raw.get('internal_link_count')),
                      'custom_product_link_count':crm_int(raw.get('product_link_count')),
                      'custom_sitemap_url_count':crm_int(raw.get('sitemap_url_count')),
                      'custom_price_signal_count':crm_int((raw.get('verification_facts') or {}).get('price_signal_count')),
                      'custom_response_ms':crm_int((raw.get('verification_facts') or {}).get('response_ms')),
                      'custom_taxonomy_confidence':crm_score(row.get('taxonomy_confidence')),
                      'custom_taxonomy_review_status':row.get('taxonomy_review_status') or '',
                      'custom_priority_score':crm_score(row.get('priority_score')),
                      'custom_data_quality_score':crm_score(row.get('data_quality_score')),
                      'custom_funnel_entry_status':{'Ready':'آماده ورود','Needs Review':'نیازمند بررسی','Blocked':'متوقف'}.get(row.get('funnel_entry_status'),row.get('funnel_entry_status') or ''),
                      'custom_funnel_entry_reason':row.get('funnel_entry_reason') or '',
                      'custom_payment_gateways':text_value(raw.get('verified_gateway') or raw.get('payment_gateways')),
                      'custom_enamad_status':crm_enamad(raw.get('enamad_summary') or raw.get('enamad_status')),
                      'custom_product_categories':text_value(raw.get('product_categories') or raw.get('categories')),
                      'custom_contact_address':text_value(raw.get('address') or raw.get('contact_address')),
                      'custom_province':row.get('province') or '','custom_city':row.get('city') or '',
                      'custom_website_infra':row.get('website_infra') or '',
                      'custom_first_seen_at':crm_dt(row.get('first_seen_utc')),
                      'custom_last_seen_at':crm_dt(row.get('last_seen_utc')),
                      'custom_checked_at':crm_dt(row.get('checked_at_utc')),
                      'custom_verified_at':crm_dt(row.get('verified_at_utc')),
                      'custom_ssu_latest_status':row.get('ssu_latest_status') or '',
                      'custom_ssu_request_id':row.get('ssu_latest_request_id') or ''}
                    reprocess_active=(row.get('crm_review_action') or '').startswith('reprocess:')
                    reprocess_done=reprocess_active and (
                        row.get('validation_status') == 'Invalid' or
                        (row.get('verification_status') in {'Verified','Partial','Rejected'} and not row.get('verification_refresh_needed'))
                    )
                    if reprocess_done:
                        payload['status']='در انتظار بررسی مدیر'
                        payload['custom_manager_decision']='در انتظار تصمیم'
                        payload['custom_manager_reason']='سایت همچنان در دسترس نیست' if row.get('validation_status') == 'Invalid' else ''
                        payload['custom_manager_review_status']='در انتظار بررسی'
                    owner=CRM_VERTICAL_OWNERS.get(crm_vertical) or CRM_UNCLASSIFIED_OWNER
                    payload['custom_do_not_contact']=1 if row.get('do_not_contact') else 0
                    payload['custom_do_not_contact_reason']=row.get('do_not_contact_reason') or ''
                    payload['custom_contract_status']=row.get('contract_status') or ''
                    payload['custom_contract_match_domain']=row.get('contract_match_domain') or ''
                    if row.get('do_not_contact'):
                        payload['status']='قبلاً فعال شده — عدم پیگیری'
                        # Contracted merchants stay in the audit database but
                        # never have an operational sales owner.
                        payload['lead_owner']=''
                    result=None
                    try:
                        lookup=await client.get(f'{CRM_BASE_URL}/api/resource/CRM Lead',params={'filters':json.dumps([['custom_leadops_id','=',row['lead_id']]]),'fields':json.dumps(['name','lead_owner']),'limit_page_length':1})
                        existing=(lookup.json().get('data') or []) if lookup.status_code<400 else []
                        if not existing:
                            by_site=await client.get(f'{CRM_BASE_URL}/api/resource/CRM Lead',params={'filters':json.dumps([['website','=',payload['website']]]),'fields':json.dumps(['name','lead_owner']),'limit_page_length':1})
                            existing=(by_site.json().get('data') or []) if by_site.status_code<400 else []
                        if existing:
                            crm_name=existing[0]['name']
                            existing_owner=existing[0].get('lead_owner')
                            vertical_managers=set(CRM_VERTICAL_OWNERS.values())
                            # Preserve a specialist assignment. If taxonomy was
                            # corrected while the lead is still owned by a
                            # vertical manager, move it to the new manager.
                            movable_review_owners=vertical_managers | {
                                CRM_UNCLASSIFIED_OWNER, CRM_LEGACY_CENTRAL_REVIEW_OWNER, '', None
                            }
                            if not row.get('do_not_contact') and existing_owner in movable_review_owners:
                                # Admins must never become operational owners. A
                                # classified lead belongs to its vertical manager;
                                # an unclassified lead stays explicitly unassigned.
                                if existing_owner != owner:
                                    payload['lead_owner']=owner
                            result=await client.put(f"{CRM_BASE_URL}/api/resource/CRM Lead/{quote(crm_name,safe='')}",json=payload)
                        else:
                            payload['status']='در انتظار بررسی مدیر'
                            payload['custom_manager_decision']='در انتظار تصمیم'
                            payload['custom_manager_reason']=''
                            payload['custom_manager_review_status']='در انتظار بررسی'
                            if row.get('do_not_contact'):
                                payload['status']='قبلاً فعال شده — عدم پیگیری'
                            if owner: payload['lead_owner']=owner
                            result=await client.post(f'{CRM_BASE_URL}/api/resource/CRM Lead',json=payload)
                            crm_name=result.json()['data']['name'] if result.status_code<400 else ''
                        result.raise_for_status()
                        with conn() as c: c.execute("""UPDATE leads SET crm_sync_status='Synced',crm_lead_name=%s,crm_synced_at=now(),
                          crm_sync_error=NULL,crm_sync_attempts=0,next_crm_sync_at=NULL,
                          crm_review_action=CASE WHEN crm_review_action LIKE 'reprocess:%%' AND %s THEN NULL ELSE crm_review_action END,
                          updated_at=now() WHERE lead_id=%s""",(crm_name,reprocess_done,row['lead_id']))
                        processed+=1
                    except Exception as e:
                        attempts=int(row.get('crm_sync_attempts') or 0)+1; delay=min(21600,300*(2**min(attempts-1,6)))
                        response_text=(result.text[:1200] if result is not None else '')
                        detail=(str(e)+' | response='+response_text)[:1800]
                        with conn() as c: c.execute("UPDATE leads SET crm_sync_status='Retry',crm_sync_attempts=%s,next_crm_sync_at=now()+(%s*interval '1 second'),crm_sync_error=%s WHERE lead_id=%s",(attempts,delay,detail,row['lead_id']))
                        errors+=1
                if rows:
                    with conn() as c: c.execute("INSERT INTO job_runs(job_name,worker_id,started_at,finished_at,status,processed,error_count,details) VALUES('crm_sync','vps-crm',%s,now(),%s,%s,%s,%s::jsonb)",(started,'ok' if errors==0 else 'partial',processed,errors,json.dumps({'selected':len(rows)})))
                pipeline_mark('crm_sync', status='idle', selected=len(rows), processed=processed, errors=errors, last_finished_at=now().isoformat())
            except Exception as e: print('crm sync loop error',repr(e),flush=True)
            # Requests remain sequential to protect Frappe, but a long idle gap
            # after every successful batch made large corrective backfills take
            # many hours. The two-second gap keeps pressure bounded while letting
            # the measured response time determine the effective throughput.
            await asyncio.sleep(2 if rows else 60)

async def crm_intake_loop():
    """Resolve manager-created CRM leads against Lead Collection by domain."""
    if not all((CRM_BASE_URL,CRM_SITE_HOST,CRM_API_KEY,CRM_API_SECRET)):
        return
    headers={'Authorization':f'token {CRM_API_KEY}:{CRM_API_SECRET}','Host':CRM_SITE_HOST,'Content-Type':'application/json'}
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT,headers=headers) as client:
        while True:
            try:
                response=await client.get(f'{CRM_BASE_URL}/api/resource/CRM Lead',params={
                    'filters':json.dumps([['custom_intake_requested','=',1]]),
                    'fields':json.dumps(['name','website','organization','lead_name','lead_owner','custom_leadops_id']),
                    'limit_page_length':50,
                })
                response.raise_for_status()
                for item in response.json().get('data') or []:
                    website=item.get('website') or ''
                    domain=domain_of(website)
                    result_text=''
                    if not domain:
                        result_text='آدرس سایت معتبر نیست؛ آدرس کامل سایت را وارد کنید.'
                        await client.put(f"{CRM_BASE_URL}/api/resource/CRM Lead/{quote(item['name'],safe='')}",json={'custom_intake_requested':0,'custom_intake_result':result_text})
                        continue
                    duplicate_crm_name=None
                    with conn() as c:
                        # A corrected website represents a new normalized-domain
                        # lookup. Release an older link held by the same CRM card
                        # before attaching the corrected domain.
                        c.execute("""UPDATE leads SET crm_lead_name=NULL,crm_sync_status='Synced',updated_at=now()
                          WHERE crm_lead_name=%s AND domain<>%s""",(item['name'],domain))
                        existing=c.execute("SELECT lead_id,crm_lead_name FROM leads WHERE domain=%s",(domain,)).fetchone()
                        if existing:
                            lid=existing['lead_id']
                            duplicate_crm_name=existing.get('crm_lead_name') if existing.get('crm_lead_name') and existing.get('crm_lead_name')!=item['name'] else None
                            if duplicate_crm_name:
                                c.execute("""UPDATE leads SET crm_sync_status=CASE WHEN funnel_entry_status='Ready' THEN 'Pending' ELSE crm_sync_status END,
                                  crm_sync_attempts=0,next_crm_sync_at=NULL,updated_at=now() WHERE lead_id=%s""",(lid,))
                                result_text=f'این دامنه قبلا در {duplicate_crm_name} ثبت شده؛ رکورد اصلی برای شما قابل مشاهده شد.'
                            else:
                                c.execute("""UPDATE leads SET business_name=COALESCE(NULLIF(%s,''),business_name),
                                  crm_lead_name=%s,crm_sync_status=CASE WHEN funnel_entry_status='Ready' THEN 'Pending' ELSE crm_sync_status END,
                                  crm_sync_attempts=0,next_crm_sync_at=NULL,updated_at=now() WHERE lead_id=%s""",
                                  (item.get('organization') or item.get('lead_name') or '',item['name'],lid))
                                result_text='رکورد موجود در Lead Collection پیدا و به همین لید متصل شد.'
                        else:
                            lid=lead_id(domain)
                            c.execute("""INSERT INTO leads(lead_id,domain,business_name,source_url,validation_status,
                              website_state,funnel_entry_status,payload,crm_lead_name,crm_sync_status)
                              VALUES(%s,%s,%s,%s,'Pending','unknown','Needs Review',%s::jsonb,%s,'Synced')""",
                              (lid,domain,item.get('organization') or item.get('lead_name') or domain,website,
                               json.dumps({'source':'crm_manual','requested_by':item.get('lead_owner')},ensure_ascii=False),item['name']))
                            result_text='دامنه جدید بود؛ به Lead Collection و صف اعتبارسنجی اضافه شد.'
                        c.execute("""INSERT INTO lead_sources(lead_id,source_id,source_url) VALUES(%s,'crm_manual',%s)
                          ON CONFLICT(lead_id,source_id) DO UPDATE SET source_url=EXCLUDED.source_url,last_seen_utc=now()""",(lid,website))
                    if duplicate_crm_name:
                        closed=await client.post(f'{CRM_BASE_URL}/api/method/crm.api.session.close_duplicate_intake',json={
                          'lead':item['name'],'original':duplicate_crm_name,
                          'owner':item.get('lead_owner') or '','message':result_text})
                        closed.raise_for_status()
                        continue
                    else:
                        update={'custom_intake_requested':0,'custom_intake_result':result_text,'custom_leadops_id':lid}
                    result=await client.put(f"{CRM_BASE_URL}/api/resource/CRM Lead/{quote(item['name'],safe='')}",json=update)
                    result.raise_for_status()
            except Exception as e:
                print('crm intake loop error',repr(e),flush=True)
            await asyncio.sleep(20)

MANAGER_REVIEW_VALIDATION = {
    'آدرس سایت اشتباه یا ناقص',
    'سایت باز نمی‌شود یا پاسخ نمی‌دهد',
    'دسترسی سایت به شبکه یا موقعیت جغرافیایی محدود است',
}
MANAGER_REVIEW_VERIFICATION = {
    'فروش آنلاین یا درگاه نیازمند بررسی',
    'اطلاعات تماس یا آدرس نیازمند بررسی',
    'دسته‌بندی کسب‌وکار نیازمند بررسی',
    'اطلاعات اینماد نیازمند بررسی',
    'امتیازها و سیگنال‌های فروش نیازمند بررسی',
    'مسیر خرید پیدا نشد',
    'مسیر خرید یا پرداخت خراب است',
    'UI/UX خرید ضعیف است',
    'اطلاعات اعتماد، اینماد یا درگاه ناقص است',
    'نیازمند ارزیابی مجدد امتیازها',
    'وضعیت فروش آنلاین اشتباه است',
    'درگاه‌های پرداخت اشتباه یا ناقص است',
    'وضعیت اینماد اشتباه یا ناقص است',
}

MANAGER_REJECT_REASONS = {
    'قبلاً برای قرارداد اقدام شده و احتمال موفقیت پایین است',
    'قبلاً قرارداد فعال دارد', 'کسب‌وکار غیرفعال است', 'رکورد تکراری است',
    'خارج از دامنه کسب‌وکارهای هدف است', 'ریسک حقوقی یا اعتباری دارد',
}

async def crm_manager_review_loop():
    """Translate a manager's business-language decision into the proper processing queue."""
    if not all((CRM_BASE_URL,CRM_SITE_HOST,CRM_API_KEY,CRM_API_SECRET)):
        return
    headers={'Authorization':f'token {CRM_API_KEY}:{CRM_API_SECRET}','Host':CRM_SITE_HOST,'Content-Type':'application/json'}
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT,headers=headers) as client:
        while True:
            try:
                response=await client.get(f'{CRM_BASE_URL}/api/resource/CRM Lead',params={
                    'filters':json.dumps([['custom_manager_decision','!=','در انتظار تصمیم']]),
                    'fields':json.dumps(['name','organization','website','mobile_no','email','lead_owner','custom_contact_address','custom_province','custom_city','custom_leadops_id','custom_manager_decision','custom_manager_reason','custom_manager_return_reason','custom_manager_reject_reason','custom_manager_mass_reason','custom_manager_review_note','custom_category_fa','modified_by']),
                    'order_by':'modified desc',
                    'limit_page_length':100,
                })
                response.raise_for_status()
                for item in response.json().get('data') or []:
                    action=(item.get('custom_manager_decision') or '').strip()
                    if action == 'تأیید و ورود به فروش':
                        action = 'تأیید و اساین'
                    reason=({
                        'تأیید و اساین':item.get('custom_manager_reason'),
                        'بازگشت برای بررسی خودکار':item.get('custom_manager_return_reason'),
                        'رد از فروش مستقیم':item.get('custom_manager_reject_reason'),
                        'اضافه شدن به جذب انبوه':item.get('custom_manager_mass_reason'),
                    }.get(action) or '').strip()
                    lid=(item.get('custom_leadops_id') or '').strip()
                    if not lid or action not in {'تأیید و اساین','بازگشت برای بررسی خودکار','رد از فروش مستقیم','اضافه شدن به جذب انبوه'} or (action != 'تأیید و اساین' and not reason):
                        continue
                    with conn() as c:
                        row=c.execute('SELECT crm_review_action,category_fa,contact_phone,contact_email,province,city,business_name FROM leads WHERE lead_id=%s',(lid,)).fetchone()
                        decision_key=action+':'+reason
                        if not row:
                            continue
                        # A manager-confirmed standard category is authoritative.
                        # Derive its parent levels from the controlled taxonomy so
                        # free text can never create inconsistent combinations.
                        category=(item.get('custom_category_fa') or '').strip()
                        taxonomy_item=TAXONOMY_BY_CATEGORY.get(category)
                        if taxonomy_item:
                            correction={'category_fa':category,
                              'super_category_fa':taxonomy_item['super_category_fa'],
                              'owning_vertical':taxonomy_item['owning_vertical'],
                              'reviewed_by':item.get('modified_by'),'reviewed_at':now().isoformat()}
                            c.execute("""UPDATE leads SET category_fa=%s,super_category_fa=%s,owning_vertical=%s,
                              taxonomy_confidence=100,taxonomy_review_status='تأیید مدیر ورتیکال',
                              payload=payload||%s::jsonb,updated_at=now() WHERE lead_id=%s""",
                              (category,taxonomy_item['super_category_fa'],taxonomy_item['owning_vertical'],
                               json.dumps({'manager_taxonomy_correction':correction},ensure_ascii=False),lid))
                        # Human corrections are authoritative operational data;
                        # keep structured columns and an auditable payload copy.
                        human_patch={
                          'business_name':(item.get('organization') or '').strip(),
                          'contact_phone':(item.get('mobile_no') or '').strip(),
                          'contact_email':(item.get('email') or '').strip(),
                          'province':(item.get('custom_province') or '').strip(),
                          'city':(item.get('custom_city') or '').strip(),
                          'contact_address':(item.get('custom_contact_address') or '').strip(),
                          'corrected_by':item.get('modified_by'),'corrected_at':now().isoformat(),
                        }
                        c.execute("""UPDATE leads SET
                          business_name=COALESCE(NULLIF(%s,''),business_name),
                          contact_phone=COALESCE(NULLIF(%s,''),contact_phone),
                          contact_email=COALESCE(NULLIF(%s,''),contact_email),
                          province=COALESCE(NULLIF(%s,''),province),city=COALESCE(NULLIF(%s,''),city),
                          payload=payload||%s::jsonb,updated_at=now() WHERE lead_id=%s""",
                          (human_patch['business_name'],human_patch['contact_phone'],human_patch['contact_email'],
                           human_patch['province'],human_patch['city'],json.dumps({'crm_human_correction':human_patch},ensure_ascii=False),lid))
                        if row.get('crm_review_action') in (decision_key,'reprocess:'+decision_key):
                            continue
                        if action == 'بازگشت برای بررسی خودکار' and reason in MANAGER_REVIEW_VALIDATION:
                            c.execute("""UPDATE leads SET validation_status='Pending',verification_status=NULL,
                              next_validation_at=now(),next_verification_at=NULL,funnel_entry_status='Needs Review',
                              funnel_entry_reason=%s,crm_review_action=%s,crm_review_action_at=now(),updated_at=now()
                              WHERE lead_id=%s""",(reason,'reprocess:'+action+':'+reason,lid))
                            crm_status='نیازمند بررسی مجدد سایت'
                            queue_text='در صف بررسی مجدد دسترسی و اعتبار سایت قرار گرفت.'
                        elif action == 'بازگشت برای بررسی خودکار':
                            c.execute("""UPDATE leads SET validation_status=CASE WHEN validation_status='Pending' THEN 'Valid' ELSE validation_status END,
                              verification_status='Pending',next_verification_at=now(),funnel_entry_status='Needs Review',
                              funnel_entry_reason=%s,crm_review_action=%s,crm_review_action_at=now(),updated_at=now()
                              WHERE lead_id=%s""",(reason,'reprocess:'+action+':'+reason,lid))
                            crm_status='نیازمند تکمیل مجدد اطلاعات'
                            queue_text='در صف تکمیل و راستی‌آزمایی مجدد اطلاعات قرار گرفت.'
                        elif action == 'تأیید و اساین':
                            c.execute("UPDATE leads SET crm_review_action=%s,crm_review_action_at=now() WHERE lead_id=%s",(action+':'+reason,lid))
                            crm_status='تخصیص داده شده' if item.get('lead_owner') else 'آماده تخصیص'; queue_text='بررسی مدیر تکمیل شد و لید به کارشناس منتخب تخصیص یافت.' if item.get('lead_owner') else 'بررسی مدیر تکمیل شد؛ لید آماده تخصیص به کارشناس است.'
                        elif action == 'اضافه شدن به جذب انبوه':
                            c.execute("UPDATE leads SET crm_review_action=%s,crm_review_action_at=now() WHERE lead_id=%s",(action+':'+reason,lid))
                            crm_status='اضافه شدن به جذب انبوه'; queue_text='از فرایند هانت خارج و برای جذب انبوه علامت‌گذاری شد.'
                        else:
                            c.execute("UPDATE leads SET crm_review_action=%s,crm_review_action_at=now() WHERE lead_id=%s",(action+':'+reason,lid))
                            crm_status='مختومه بدون جذب'; queue_text='با تصمیم مدیر از فروش مستقیم خارج شد.'
                    note=(item.get('custom_manager_review_note') or '').strip()
                    update={'status':crm_status,'custom_manager_reason':reason,'custom_manager_review_status':action+(' — '+reason if reason else ''),'custom_manager_reviewed_by':item.get('modified_by'),
                      'custom_manager_reviewed_at':now().replace(tzinfo=None).strftime('%Y-%m-%d %H:%M:%S'),
                      'custom_manager_review_note':(note+'\n' if note else '')+queue_text}
                    if action in {'رد از فروش مستقیم','اضافه شدن به جذب انبوه'}:
                        update.update({'lost_reason':'Other','lost_notes':reason})
                    result=await client.put(f"{CRM_BASE_URL}/api/resource/CRM Lead/{quote(item['name'],safe='')}",json=update)
                    result.raise_for_status()
            except Exception as e:
                print('crm manager review loop error',repr(e),flush=True)
            await asyncio.sleep(30)

@asynccontextmanager
async def lifespan(app):
    await init_db()
    app.state.stop=False
    # Digipay is collected at the Cloudflare edge because its redirected store
    # pages throttle the foreign VPS IP.  The VPS remains the orchestrator and
    # database owner; running the same collector here would only create timeouts.
    # Development starts with no collectors, website checks, or CRM writes.
    # Production must explicitly opt in with ENABLE_BACKGROUND_PIPELINES=true.
    factories = {
        'validate': lambda: process_loop('validate',validate_one,24,12),
        'verify': lambda: process_loop('verify',verify_one,20,8),
        'monitor': monitor_loop,
        'crm_sync': crm_sync_loop,
        'crm_intake': crm_intake_loop,
        'crm_manager_review': crm_manager_review_loop,
    } if ENABLE_BACKGROUND_PIPELINES else {}
    if not factories:
        print('background pipelines disabled; set ENABLE_BACKGROUND_PIPELINES=true only in an approved environment', flush=True)
    tasks=[asyncio.create_task(supervise(name,factory),name=f'leadops:{name}') for name,factory in factories.items()]
    app.state.pipeline_tasks=tasks
    yield
    app.state.stop=True
    for t in tasks: t.cancel()

app=FastAPI(title='Snapp Pay LeadOps',lifespan=lifespan)

@app.get('/health')
def health():
    with conn() as c:
        counts=c.execute("""SELECT count(*) total,
          count(*) FILTER(WHERE do_not_contact=false AND validation_status='Pending' AND (next_validation_at IS NULL OR next_validation_at<=now())) pending_validation,
          count(*) FILTER(WHERE do_not_contact=false AND validation_status IN('Valid','Review') AND ((verification_status IS NULL OR verification_status IN('','Pending','Retry')) OR verification_refresh_needed=true) AND (next_verification_at IS NULL OR next_verification_at<=now())) pending_verification,
          count(*) FILTER(WHERE (funnel_entry_status='Ready' OR do_not_contact=true OR crm_lead_name IS NOT NULL)
            AND (crm_sync_status IN('Pending','Retry') OR crm_synced_at IS NULL OR crm_synced_at<updated_at)
            AND crm_sync_attempts<10 AND (next_crm_sync_at IS NULL OR next_crm_sync_at<=now())) pending_crm_sync
          FROM leads""").fetchone()
        sources=c.execute('SELECT source_id,cursor_value,last_status,last_message,processed_total,next_run_at,updated_at FROM source_state ORDER BY source_id').fetchall()
    tasks=[]
    for task in getattr(app.state,'pipeline_tasks',[]):
        name=task.get_name().removeprefix('leadops:')
        tasks.append({'name':name,'done':task.done(),'cancelled':task.cancelled(),'state':PIPELINE_STATE.get(name,{})})
    return {'ok':not any(t['done'] and not t['cancelled'] for t in tasks),'role':'primary-orchestrator','time':now(),'counts':counts,'pipelines':tasks,'sources':sources}

@app.get('/v1/worker/task',dependencies=[Depends(auth_worker)])
def next_task(worker_id:str):
    lease=now()+timedelta(minutes=4)
    with conn() as c, c.transaction():
        # The suspended central Cloudflare account must never receive work,
        # even if its cron or credentials become active again.
        if worker_id!='compute-2-torob-300001-600000':
            return {'ok':True,'task':None,'retry_after':86400,'worker_status':'disabled'}
        # One external collection batch per ten minutes.  The Worker may wake
        # more often, but the orchestrator is the authoritative rate limiter.
        recent=c.execute("SELECT max(finished_at) finished_at FROM job_runs WHERE job_name='collect' AND worker_id=%s",(worker_id,)).fetchone()
        if recent and recent['finished_at'] and recent['finished_at']>now()-timedelta(minutes=10):
            wait=max(60,int((recent['finished_at']+timedelta(minutes=10)-now()).total_seconds()))
            return {'ok':True,'task':None,'retry_after':wait,'worker_status':'rate_limited'}
        account='secondary' if 'compute-2' in worker_id else 'central'
        c.execute("INSERT INTO worker_usage(day,worker_id,account_id,invocations,external_subrequests) VALUES(current_date,%s,%s,1,1) ON CONFLICT(day,worker_id) DO UPDATE SET invocations=worker_usage.invocations+1,external_subrequests=worker_usage.external_subrequests+1,last_seen=now()",(worker_id,account))
        # Digipay's robots policy disallows query-string crawling, so the
        # source remains registered but is paused until an approved API/feed
        # is available. Torob /shop/ is not disallowed by robots.txt; any
        # explicit anti-bot response still triggers a long backoff below.
        supported=('torob_shop_ids','mori_assistants','emalls_shops')
        row=c.execute("SELECT * FROM source_state WHERE source_id=ANY(%s) AND (lease_until IS NULL OR lease_until<now()) AND (next_run_at IS NULL OR next_run_at<=now()) ORDER BY updated_at FOR UPDATE SKIP LOCKED LIMIT 1",(list(supported),)).fetchone()
        if not row:return {'ok':True,'task':None,'retry_after':600}
        c.execute("UPDATE source_state SET lease_owner=%s,lease_until=%s,last_status='leased',updated_at=now() WHERE source_id=%s",(worker_id,lease,row['source_id']))
    # Free Workers allow a limited number of outbound subrequests. Reserve
    # capacity for orchestrator calls and retries.
    size={'torob_shop_ids':2,'mori_assistants':3,'emalls_shops':5}.get(row['source_id'],1)
    return {'ok':True,'task':{'source_id':row['source_id'],'cursor':row['cursor_value'],'batch_size':size,'lease_until':lease}}

@app.post('/v1/worker/result',dependencies=[Depends(auth_worker)])
async def worker_result(req:Request):
    body=await req.json(); worker=body.get('worker_id','unknown'); task=body.get('task') or {}; rows=body.get('leads') or []; source=task.get('source_id','unknown'); accepted=0; new_count=0
    with conn() as c, c.transaction():
        state=c.execute("SELECT cursor_value,lease_owner FROM source_state WHERE source_id=%s FOR UPDATE",(source,)).fetchone()
        if not state: raise HTTPException(400,'unknown source')
        if state['lease_owner']!=worker or int(state['cursor_value'] or 0)!=int(task.get('cursor') or 0):
            raise HTTPException(409,'stale or foreign worker result')
        for raw in rows:
            d=domain_of(raw.get('domain') or raw.get('website') or raw.get('url'))
            if not d: continue
            lid=lead_id(d); payload=json.dumps({**raw,'domain':d},ensure_ascii=False)
            saved=c.execute("INSERT INTO leads(lead_id,domain,business_name,source_url,payload) VALUES(%s,%s,%s,%s,%s::jsonb) ON CONFLICT(domain) DO UPDATE SET business_name=COALESCE(NULLIF(EXCLUDED.business_name,''),leads.business_name),last_seen_utc=now(),payload=leads.payload||EXCLUDED.payload,updated_at=now() RETURNING lead_id,(xmax=0) AS inserted",(lid,d,raw.get('business_name',''),raw.get('source_url',''),payload)).fetchone(); new_count+=1 if saved['inserted'] else 0
            c.execute("INSERT INTO lead_sources(lead_id,source_id,source_url) VALUES(%s,%s,%s) ON CONFLICT(lead_id,source_id) DO UPDATE SET source_url=EXCLUDED.source_url,last_seen_utc=now()",(saved['lead_id'],source,raw.get('source_url',''))); accepted+=1
        nxt=int(body.get('next_cursor',task.get('cursor',0))); target=body.get('target_cursor'); completed=bool(body.get('completed',False))
        probed=int(body.get('probed',0)); start=int(task.get('cursor',0)); end=max(start,nxt-1)
        resume_cursor=0 if completed else nxt
        delay='24 hours' if completed else ('10 minutes' if source in ('torob_shop_ids','emalls_shops') else '5 minutes')
        status='cycle_complete' if completed else 'ok'
        c.execute("UPDATE source_state SET cursor_value=%s,target_cursor=COALESCE(%s,target_cursor),lease_owner=NULL,lease_until=NULL,next_run_at=now()+(%s::interval),last_status=%s,last_message=%s,processed_total=processed_total+%s,probed_total=probed_total+%s,matched_total=matched_total+%s,new_total=new_total+%s,duplicate_total=duplicate_total+%s,last_range_start=%s,last_range_end=%s,last_success_at=now(),cycle_count=cycle_count+(CASE WHEN %s THEN 1 ELSE 0 END),last_completed_at=CASE WHEN %s THEN now() ELSE last_completed_at END,failures=0,updated_at=now() WHERE source_id=%s AND lease_owner=%s",(resume_cursor,target,delay,status,f'found={accepted}; new={new_count}; probed={probed}; completed={completed}',accepted,probed,accepted,new_count,accepted-new_count,start,end,completed,completed,source,worker))
        c.execute("INSERT INTO job_runs(job_name,worker_id,finished_at,status,processed,details) VALUES('collect',%s,now(),'ok',%s,%s::jsonb)",(worker,accepted,json.dumps({'source':source,'probed':probed,'new':new_count,'duplicates':accepted-new_count})))
        c.execute("UPDATE worker_usage SET external_subrequests=external_subrequests+%s,pages_probed=pages_probed+%s,leads_found=leads_found+%s,last_seen=now() WHERE day=current_date AND worker_id=%s",(probed+1,probed,accepted,worker))
    return {'ok':True,'accepted':accepted,'new':new_count,'duplicates':accepted-new_count,'next_cursor':nxt}

@app.post('/v1/worker/failure',dependencies=[Depends(auth_worker)])
async def worker_failure(req:Request):
    body=await req.json(); worker=body.get('worker_id','unknown'); task=body.get('task') or {}; source=task.get('source_id'); delay=max(30,min(3600,int(body.get('retry_after') or 120))); message=str(body.get('error') or 'worker failure')[:500]
    if source=='digipay_stores' and re.search(r'timeout|aborted',message,re.I): delay=21600
    if source=='torob_shop_ids' and re.search(r'HTTP\s*(403|429|490)|blocked|captcha|challenge|rate.?limit',message,re.I):
        delay=86400
    if source=='emalls_shops' and re.search(r'HTTP\s*(403|429)|blocked|captcha|challenge|rate.?limit',message,re.I):
        delay=86400
    with conn() as c, c.transaction():
        account='secondary' if 'compute-2' in worker else 'central'
        c.execute("INSERT INTO worker_usage(day,worker_id,account_id,errors) VALUES(current_date,%s,%s,1) ON CONFLICT(day,worker_id) DO UPDATE SET errors=worker_usage.errors+1,last_seen=now()",(worker,account))
        if source: c.execute("UPDATE source_state SET lease_owner=NULL,lease_until=NULL,next_run_at=now()+(%s*interval '1 second'),last_status='backoff',last_message=%s,failures=failures+1,updated_at=now() WHERE source_id=%s AND lease_owner=%s AND cursor_value=%s",(delay,message,source,worker,int(task.get('cursor') or 0)))
        c.execute("INSERT INTO job_runs(job_name,worker_id,finished_at,status,error_count,details) VALUES('collect',%s,now(),'error',1,%s::jsonb)",(worker,json.dumps({'source':source,'error':message,'retry_after':delay},ensure_ascii=False)))
    return {'ok':True,'retry_after':delay}

@app.post('/v1/sources/ssu',dependencies=[Depends(auth_worker)])
async def import_ssu(req:Request):
    body=await req.json(); rows=body.get('leads') or body.get('rows') or []; source_tab=str(body.get('source_tab') or 'SSU').upper()
    if source_tab not in {'NBO','CRM'}: raise HTTPException(400,'source_tab must be NBO or CRM')
    if not isinstance(rows,list) or len(rows)>1000: raise HTTPException(400,'rows must be an array with at most 1000 rows')
    accepted=0; new_count=0; rejected=0; changed=0; linked=0; affected_lids=set()
    with conn() as c, c.transaction():
        for offset,raw in enumerate(rows):
            if not isinstance(raw,dict): rejected+=1; continue
            request_id=raw_pick(raw,'request_id','Request ID','کد درخواست')
            if not request_id: request_id=f'row-{int(body.get("start_row") or 2)+offset}'
            website=raw_pick(raw,'website','domain','url','Website URL','URL Site'); d=domain_of(website)
            status=raw_pick(raw,'status','Status','وضعیت درخواست پذیرنده','وضعیت')
            required=raw_pick(raw,'required_editing_reason','Required Editing Reason','Sub Reason')
            cancelled=raw_pick(raw,'cancel_reason','Cancel Reason')
            updated_raw=raw_pick(raw,'updated_at','Updated At','Modified On')
            status_changed_at=parse_source_date(updated_raw,source_tab)
            created_raw=raw_pick(raw,'created_at','Created At','تاریخ ایجاد')
            source_created_at=parse_source_date(created_raw,source_tab) or now()
            target,target_reason=ssu_target(source_tab,status,status_changed_at,required,cancelled)
            row_hash=hashlib.sha256(json.dumps(raw,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
            lid=None
            if d:
                lid=lead_id(d); name=clean_display_text(raw_pick(raw,'business_name','Brand Name (fa)','نام تجاری') or ' '.join(filter(None,[raw_pick(raw,'نام مالک کسب و کار','Owner Name'),raw_pick(raw,'نام خانوادگی مالک کسب و کار','Owner Family')])),140)
                phone=raw_pick(raw,'phone','Owner Mobile No.','Owner Mobile','Requester Mobile No.','business owner agent phone'); email=raw_pick(raw,'email','Owner Email'); province=raw_pick(raw,'province','Owner Province','Province'); city=raw_pick(raw,'city','Owner City','City'); infra=raw_pick(raw,'website_infra','Website Infra','Site Technology')
                source_category=raw_pick(raw,'Category (fa)','دسته بندی','category','Category')
                store_type=raw_pick(raw,'نوع فروشگاه','Store Type')
                payload=json.dumps({'ssu_latest':{'source_tab':source_tab,'request_id':request_id,'status':status,'sales_target_status':target,'sales_target_reason':target_reason},'domain':d,'source_category':source_category,'source_category_name':source_category,'description':store_type},ensure_ascii=False)
                saved=c.execute("INSERT INTO leads(lead_id,domain,business_name,source_url,contact_phone,contact_email,province,city,website_infra,ssu_sales_target_status,ssu_latest_status,ssu_latest_request_id,first_seen_utc,payload) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb) ON CONFLICT(domain) DO UPDATE SET business_name=COALESCE(NULLIF(EXCLUDED.business_name,''),leads.business_name),contact_phone=COALESCE(NULLIF(EXCLUDED.contact_phone,''),leads.contact_phone),contact_email=COALESCE(NULLIF(EXCLUDED.contact_email,''),leads.contact_email),province=COALESCE(NULLIF(EXCLUDED.province,''),leads.province),city=COALESCE(NULLIF(EXCLUDED.city,''),leads.city),website_infra=COALESCE(NULLIF(EXCLUDED.website_infra,''),leads.website_infra),ssu_sales_target_status=EXCLUDED.ssu_sales_target_status,ssu_latest_status=EXCLUDED.ssu_latest_status,ssu_latest_request_id=EXCLUDED.ssu_latest_request_id,last_seen_utc=now(),payload=leads.payload||EXCLUDED.payload,updated_at=now() RETURNING lead_id,(xmax=0) AS inserted",(lid,d,name,website,phone,email,province,city,infra,target,status,request_id,source_created_at,payload)).fetchone()
                lid=saved['lead_id']; affected_lids.add(lid); new_count+=1 if saved['inserted'] else 0; linked+=1
                c.execute("INSERT INTO lead_sources(lead_id,source_id,source_url) VALUES(%s,'ssu',%s) ON CONFLICT(lead_id,source_id) DO UPDATE SET source_url=COALESCE(NULLIF(EXCLUDED.source_url,''),lead_sources.source_url),last_seen_utc=now()",(lid,website))
            prior=c.execute("SELECT row_hash FROM ssu_applications WHERE source_tab=%s AND request_id=%s",(source_tab,request_id)).fetchone()
            changed+=1 if not prior or prior['row_hash']!=row_hash else 0
            c.execute("INSERT INTO ssu_applications(source_tab,request_id,lead_id,domain,source_row,created_at_raw,updated_at_raw,source_created_at,status_changed_at,application_status,required_editing_reason,cancel_reason,sales_target_status,sales_target_reason,row_hash,raw_data) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb) ON CONFLICT(source_tab,request_id) DO UPDATE SET lead_id=COALESCE(EXCLUDED.lead_id,ssu_applications.lead_id),domain=COALESCE(EXCLUDED.domain,ssu_applications.domain),source_row=EXCLUDED.source_row,created_at_raw=EXCLUDED.created_at_raw,updated_at_raw=EXCLUDED.updated_at_raw,source_created_at=EXCLUDED.source_created_at,status_changed_at=EXCLUDED.status_changed_at,application_status=EXCLUDED.application_status,required_editing_reason=EXCLUDED.required_editing_reason,cancel_reason=EXCLUDED.cancel_reason,sales_target_status=EXCLUDED.sales_target_status,sales_target_reason=EXCLUDED.sales_target_reason,row_hash=EXCLUDED.row_hash,raw_data=EXCLUDED.raw_data,last_seen_utc=now(),updated_at=now()",(source_tab,request_id,lid,d or None,int(raw.get('_source_row') or body.get('start_row') or 0)+offset,created_raw,updated_raw,source_created_at,status_changed_at,status,required,cancelled,target,target_reason,row_hash,json.dumps(raw,ensure_ascii=False,default=str)))
            accepted+=1
        # Any active/in-progress application suppresses sales targeting for the domain.
        if affected_lids:
            c.execute("UPDATE leads l SET ssu_sales_target_status=x.target_status,updated_at=now() FROM (SELECT lead_id,CASE WHEN bool_or(sales_target_status='Suppressed - Contract Flow') THEN 'Suppressed - Contract Flow' WHEN bool_or(sales_target_status='Suppressed - Duplicate') THEN 'Suppressed - Duplicate' WHEN bool_or(sales_target_status='Eligible - 14d Stalled') THEN 'Eligible - 14d Stalled' WHEN bool_or(sales_target_status='Waiting - 14d') THEN 'Waiting - 14d' ELSE 'Needs Review - Missing Date' END target_status FROM ssu_applications WHERE lead_id=ANY(%s) GROUP BY lead_id) x WHERE l.lead_id=x.lead_id",(list(affected_lids),))
        c.execute("UPDATE source_state SET cursor_value=(SELECT count(*) FROM ssu_applications),target_cursor=%s,last_status='ok',last_message=%s,processed_total=processed_total+%s,probed_total=probed_total+%s,matched_total=matched_total+%s,new_total=new_total+%s,duplicate_total=duplicate_total+%s,last_success_at=now(),failures=0,updated_at=now() WHERE source_id='ssu'",(body.get('total_rows'),f'{source_tab}: stored={accepted}; changed={changed}; linked={linked}; new_leads={new_count}',accepted,len(rows),linked,new_count,max(0,linked-new_count)))
        c.execute("INSERT INTO job_runs(job_name,worker_id,finished_at,status,processed,error_count,details) VALUES('collect','ssu-sheet',now(),'ok',%s,%s,%s::jsonb)",(accepted,rejected,json.dumps({'source':'ssu','source_tab':source_tab,'received':len(rows),'changed':changed,'linked':linked,'new':new_count,'rejected':rejected},ensure_ascii=False)))
    return {'ok':True,'source_tab':source_tab,'received':len(rows),'stored':accepted,'changed':changed,'linked_to_leads':linked,'new_leads':new_count,'without_valid_domain':accepted-linked,'rejected':rejected}

async def fetch_torob_shop(client,shop_id):
    r=await client.get(f'https://torob.com/shop/{shop_id}')
    html=r.text[:500000]
    if r.status_code in (429,490) or re.search(r'آیا شما یک ربات هستید|captcha|challenge',html,re.I): raise RuntimeError(f'Torob challenge HTTP {r.status_code}')
    if r.status_code>=500: raise RuntimeError(f'Torob HTTP {r.status_code}')
    if r.status_code>=400:return None
    website=BeautifulSoup((re.search(r'<a[^>]+href=["\'][^"\']*profile-website/redirect/[^"\']*["\'][^>]*>([\s\S]*?)</a>',html,re.I) or ['', ''])[1],'html.parser').get_text(' ',strip=True)
    domain=domain_of(website)
    if not domain:return None
    name=clean_display_text(BeautifulSoup((re.search(r'<h1[^>]*>([\s\S]*?)</h1>',html,re.I) or ['', ''])[1],'html.parser').get_text(' ',strip=True),140)
    return {'domain':domain,'business_name':name,'source_id':'torob_shop_ids','source_url':str(r.url),'source_record_id':str(shop_id)}

async def torob_collect_loop():
    batch=10; headers={'User-Agent':'Mozilla/5.0 (compatible; SnappPayLeadCollector/3.1; public-source-research)','Accept':'text/html,*/*;q=0.7'}
    while True:
        try:
            with conn() as c, c.transaction():
                state=c.execute("SELECT * FROM source_state WHERE source_id='torob_shop_ids' AND (lease_until IS NULL OR lease_until<now()) AND (next_run_at IS NULL OR next_run_at<=now()) FOR UPDATE SKIP LOCKED").fetchone()
                if not state: state=None
                else: c.execute("UPDATE source_state SET lease_owner='vps-iran',lease_until=now()+interval '3 minutes',last_status='leased',updated_at=now() WHERE source_id='torob_shop_ids'")
            if not state: await asyncio.sleep(10); continue
            start=int(state['cursor_value'] or 1); ids=list(range(start,start+batch))
            async with httpx.AsyncClient(timeout=httpx.Timeout(60,connect=15),follow_redirects=True,headers=headers) as client:
                sem=asyncio.Semaphore(4)
                async def one(i):
                    async with sem:return await fetch_torob_shop(client,i)
                results=await asyncio.gather(*(one(i) for i in ids),return_exceptions=True)
            blocking=[x for x in results if isinstance(x,Exception)]
            if blocking: raise blocking[0]
            leads=[x for x in results if x]; new_count=0
            with conn() as c, c.transaction():
                for raw in leads:
                    d=raw['domain']; lid=lead_id(d); payload=json.dumps(raw,ensure_ascii=False)
                    saved=c.execute("INSERT INTO leads(lead_id,domain,business_name,source_url,payload) VALUES(%s,%s,%s,%s,%s::jsonb) ON CONFLICT(domain) DO UPDATE SET business_name=COALESCE(NULLIF(EXCLUDED.business_name,''),leads.business_name),last_seen_utc=now(),payload=leads.payload||EXCLUDED.payload,updated_at=now() RETURNING lead_id,(xmax=0) AS inserted",(lid,d,raw['business_name'],raw['source_url'],payload)).fetchone(); new_count+=1 if saved['inserted'] else 0
                    c.execute("INSERT INTO lead_sources(lead_id,source_id,source_url) VALUES(%s,'torob_shop_ids',%s) ON CONFLICT(lead_id,source_id) DO UPDATE SET source_url=EXCLUDED.source_url,last_seen_utc=now()",(saved['lead_id'],raw['source_url']))
                c.execute("UPDATE source_state SET cursor_value=%s,lease_owner=NULL,lease_until=NULL,next_run_at=now()+interval '3 seconds',last_status='ok',last_message=%s,processed_total=processed_total+%s,probed_total=probed_total+%s,matched_total=matched_total+%s,new_total=new_total+%s,duplicate_total=duplicate_total+%s,last_range_start=%s,last_range_end=%s,last_success_at=now(),failures=0,updated_at=now() WHERE source_id='torob_shop_ids' AND lease_owner='vps-iran'",(ids[-1]+1,f'found={len(leads)}; new={new_count}; probed={len(ids)}',len(leads),len(ids),len(leads),new_count,len(leads)-new_count,ids[0],ids[-1]))
                c.execute("INSERT INTO job_runs(job_name,worker_id,finished_at,status,processed,details) VALUES('collect','vps-iran',now(),'ok',%s,%s::jsonb)",(len(leads),json.dumps({'source':'torob_shop_ids','probed':len(ids),'new':new_count,'duplicates':len(leads)-new_count})))
            await asyncio.sleep(3)
        except asyncio.CancelledError:return
        except Exception as e:
            message=str(e)[:500]
            try:
                with conn() as c, c.transaction():
                    failures=c.execute("SELECT failures FROM source_state WHERE source_id='torob_shop_ids'").fetchone()['failures'] or 0; delay=21600 if 'challenge' in message.lower() or '490' in message else min(3600,60*2**min(failures,5))
                    c.execute("UPDATE source_state SET lease_owner=NULL,lease_until=NULL,next_run_at=now()+(%s*interval '1 second'),last_status='backoff',last_message=%s,failures=failures+1,updated_at=now() WHERE source_id='torob_shop_ids'",(delay,message))
                    c.execute("INSERT INTO job_runs(job_name,worker_id,finished_at,status,error_count,details) VALUES('collect','vps-iran',now(),'error',1,%s::jsonb)",(json.dumps({'source':'torob_shop_ids','error':message,'retry_after':delay},ensure_ascii=False),))
            except Exception:pass
            await asyncio.sleep(30)

async def digipay_collect_loop():
    headers={'User-Agent':'Mozilla/5.0 (compatible; SnappPayLeadCollector/3.1)','X-Requested-With':'XMLHttpRequest'}
    while True:
        try:
            with conn() as c, c.transaction():
                state=c.execute("SELECT * FROM source_state WHERE source_id='digipay_stores' AND (lease_until IS NULL OR lease_until<now()) AND (next_run_at IS NULL OR next_run_at<=now()) FOR UPDATE SKIP LOCKED").fetchone()
                if state:c.execute("UPDATE source_state SET lease_owner='vps-digipay',lease_until=now()+interval '3 minutes',last_status='leased',updated_at=now() WHERE source_id='digipay_stores'")
            if not state:await asyncio.sleep(8);continue
            step=int(state['cursor_value'] or 0);page=step//4;offset=(step%4)*5;total=2000
            body={'restrictions':[{'type':'collection','field':'types','values':[1],'operation':'eq'}],'orders':[{'field':'priority','order':'asc'}]}
            search_url=f'https://www.mydigipay.com/stores/search?page={page}&size=20&count=true'
            def load_search():
                req=UrlRequest(search_url,data=json.dumps(body).encode(),headers={**headers,'Content-Type':'application/json'},method='POST')
                with urlopen(req,timeout=30) as response:return response.read().decode('utf-8','ignore')
            search_html=await asyncio.to_thread(load_search)
            async with httpx.AsyncClient(timeout=httpx.Timeout(30,connect=10),follow_redirects=True,headers=headers) as client:
                profiles=list(dict.fromkeys(re.findall(r'href=["\'](https://www\.mydigipay\.com/stores/[^"\'?]+/?)',search_html,re.I)))[offset:offset+5]
                async def profile(url):
                    try:
                        x=await client.get(url);h=x.text[:400000];target=(re.search(r'goToStore\(\s*["\'](https?://[^"\']+)',h,re.I) or [None,None])[1];d=domain_of(target)
                        if not d:return None
                        name=clean_display_text(BeautifulSoup((re.search(r'<h1[^>]*>([\s\S]*?)</h1>',h,re.I) or re.search(r'<title[^>]*>([\s\S]*?)</title>',h,re.I) or ['', ''])[1],'html.parser').get_text(' ',strip=True),140)
                        return {'domain':d,'business_name':name,'source_id':'digipay_stores','source_url':url}
                    except Exception:return None
                leads=[x for x in await asyncio.gather(*(profile(p) for p in profiles)) if x];new_count=0;next_step=min(total,step+1);completed=next_step>=total
            with conn() as c,c.transaction():
                for raw in leads:
                    lid=lead_id(raw['domain']);payload=json.dumps(raw,ensure_ascii=False);saved=c.execute("INSERT INTO leads(lead_id,domain,business_name,source_url,payload) VALUES(%s,%s,%s,%s,%s::jsonb) ON CONFLICT(domain) DO UPDATE SET business_name=COALESCE(NULLIF(EXCLUDED.business_name,''),leads.business_name),last_seen_utc=now(),payload=leads.payload||EXCLUDED.payload,updated_at=now() RETURNING lead_id,(xmax=0) AS inserted",(lid,raw['domain'],raw['business_name'],raw['source_url'],payload)).fetchone();new_count+=1 if saved['inserted'] else 0;c.execute("INSERT INTO lead_sources(lead_id,source_id,source_url) VALUES(%s,'digipay_stores',%s) ON CONFLICT(lead_id,source_id) DO UPDATE SET source_url=EXCLUDED.source_url,last_seen_utc=now()",(saved['lead_id'],raw['source_url']))
                cursor=0 if completed else next_step;delay='24 hours' if completed else '5 seconds';status='cycle_complete' if completed else 'ok'
                c.execute("UPDATE source_state SET cursor_value=%s,target_cursor=2000,lease_owner=NULL,lease_until=NULL,next_run_at=now()+(%s::interval),last_status=%s,last_message=%s,processed_total=processed_total+%s,probed_total=probed_total+%s,matched_total=matched_total+%s,new_total=new_total+%s,duplicate_total=duplicate_total+%s,last_range_start=%s,last_range_end=%s,last_success_at=now(),failures=0,cycle_count=cycle_count+(CASE WHEN %s THEN 1 ELSE 0 END),last_completed_at=CASE WHEN %s THEN now() ELSE last_completed_at END,updated_at=now() WHERE source_id='digipay_stores' AND lease_owner='vps-digipay'",(cursor,delay,status,f'found={len(leads)}; new={new_count}; probed={len(profiles)+1}',len(leads),len(profiles)+1,len(leads),new_count,len(leads)-new_count,step,step,completed,completed))
                c.execute("INSERT INTO job_runs(job_name,worker_id,finished_at,status,processed,details) VALUES('collect','vps-digipay',now(),'ok',%s,%s::jsonb)",(len(leads),json.dumps({'source':'digipay_stores','probed':len(profiles)+1,'new':new_count,'duplicates':len(leads)-new_count})))
            await asyncio.sleep(5)
        except asyncio.CancelledError:return
        except Exception as e:
            message=f'{type(e).__name__}: {e!r}'[:500]
            with conn() as c,c.transaction():
                c.execute("UPDATE source_state SET lease_owner=NULL,lease_until=NULL,next_run_at=now()+interval '2 minutes',last_status='backoff',last_message=%s,failures=failures+1,updated_at=now() WHERE source_id='digipay_stores'",(message,));c.execute("INSERT INTO job_runs(job_name,worker_id,finished_at,status,error_count,details) VALUES('collect','vps-digipay',now(),'error',1,%s::jsonb)",(json.dumps({'source':'digipay_stores','error':message},ensure_ascii=False),))
            print('digipay loop error',message,flush=True)
            await asyncio.sleep(30)

async def process_loop(stage,fn,batch,concurrency):
    sem=asyncio.Semaphore(concurrency)
    while True:
        try:
            pipeline_mark(stage, status='selecting')
            clause="do_not_contact=false AND validation_status='Pending' AND (next_validation_at IS NULL OR next_validation_at<=now())" if stage=='validate' else "do_not_contact=false AND validation_status IN('Valid','Review') AND ((verification_status IS NULL OR verification_status IN('','Pending','Retry')) OR verification_refresh_needed=true) AND (next_verification_at IS NULL OR next_verification_at<=now())"
            order="first_seen_utc" if stage=='validate' else "verification_refresh_needed DESC,(CASE WHEN contact_phone IS NOT NULL OR contact_email IS NOT NULL THEN 0 ELSE 1 END),priority_score DESC NULLS LAST,first_seen_utc"
            with conn() as c: rows=c.execute(f"SELECT lead_id,domain,business_name,payload,contact_phone,contact_email,verification_status FROM leads WHERE {clause} ORDER BY {order} LIMIT %s",(batch,)).fetchall()
            if not rows:
                if stage=='verify':
                    # Upgrade legacy verdicts in bounded waves. Keeping only a
                    # small active queue prevents the historical backfill from
                    # starving newly collected leads or overloading the VPS.
                    with conn() as c, c.transaction():
                        refreshed=c.execute("""UPDATE leads SET verification_refresh_needed=true,
                          next_verification_at=now()
                          WHERE lead_id IN (SELECT lead_id FROM leads
                            WHERE do_not_contact=false AND validation_status IN('Valid','Review')
                              AND coalesce(verification_model_version,'')<>'v3.3-http-semantics'
                              AND coalesce(verification_refresh_needed,false)=false
                            ORDER BY verified_at_utc NULLS FIRST,first_seen_utc LIMIT 200)
                          RETURNING lead_id""").fetchall()
                    if refreshed:
                        pipeline_mark(stage,status='legacy_refresh_queued',selected=len(refreshed))
                        await asyncio.sleep(1); continue
                pipeline_mark(stage, status='idle', selected=0, last_finished_at=now().isoformat())
                await asyncio.sleep(20); continue
            async def one(r):
                async with sem: return await fn(r)
            batch_started=time.monotonic()
            results=await asyncio.gather(*(one(r) for r in rows),return_exceptions=True); ok=0; errors=0; error_samples=[]
            with conn() as c, c.transaction():
                for r,res in zip(rows,results):
                    if isinstance(res,Exception):
                        errors+=1; error_samples.append({'domain':r['domain'],'error':str(res)[:240]}); col='next_validation_at' if stage=='validate' else 'next_verification_at'; c.execute(f"UPDATE leads SET {col}=now()+interval '2 hours',payload=payload||%s::jsonb,updated_at=now() WHERE lead_id=%s",(json.dumps({f'{stage}_last_error':str(res)[:500]},ensure_ascii=False),r['lead_id'])); continue
                    apply_result(c,r,res,stage); ok+=1
                duration=round(time.monotonic()-batch_started,3)
                c.execute("INSERT INTO job_runs(job_name,worker_id,started_at,finished_at,status,processed,error_count,details) VALUES(%s,'vps',now()-(%s*interval '1 second'),now(),%s,%s,%s,%s::jsonb)",(stage,duration,'ok' if not errors else 'partial',ok,errors,json.dumps({'error_samples':error_samples,'duration_seconds':duration,'batch_size':len(rows),'concurrency':concurrency},ensure_ascii=False)))
            pipeline_mark(stage, status='idle', selected=len(rows), processed=ok, errors=errors, last_finished_at=now().isoformat())
            await asyncio.sleep(2 if ok else 15)
        except asyncio.CancelledError: return
        except Exception as e:
            print(stage,'loop error',repr(e),flush=True); await asyncio.sleep(30)

def apply_result(c,row,res,stage):
    payload={**(row['payload'] or {}),**res}; fields={k:v for k,v in res.items() if k in {'validation_status','verification_status','verification_model_version','verification_refresh_needed','website_status','website_state','checkout_status','purchase_flow_stage','purchase_flow_score','purchase_flow_confidence','purchase_flow_issues','owning_vertical','super_category_fa','category_fa','taxonomy_confidence','taxonomy_review_status','priority_score','priority_tier','seo_score','traffic_signal_score','sales_signal_score','data_quality_score','funnel_entry_status','funnel_entry_reason','checked_at_utc','verified_at_utc','next_validation_at','next_verification_at','contact_phone','contact_email','website_infra'}}
    fields.update({'payload':json.dumps(payload,ensure_ascii=False,default=str),'updated_at':now()}); sets=[]; vals=[]
    for k,v in fields.items(): sets.append(f"{k}=%s"+('::jsonb' if k=='payload' else '')); vals.append(v)
    vals.append(row['lead_id']); c.execute(f"UPDATE leads SET {','.join(sets)} WHERE lead_id=%s",vals)
    c.execute("""UPDATE leads SET crm_sync_status=CASE
      WHEN funnel_entry_status='Ready' OR do_not_contact=true THEN CASE WHEN crm_sync_status='Not Eligible' THEN 'Pending' ELSE crm_sync_status END
      ELSE 'Not Eligible' END,
      next_crm_sync_at=CASE WHEN funnel_entry_status='Ready' OR do_not_contact=true THEN next_crm_sync_at ELSE NULL END
      WHERE lead_id=%s""",(row['lead_id'],))

async def get_page(domain):
    headers={'User-Agent':'Mozilla/5.0 (compatible; SnappPayLeadVerifier/2.0)'}
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT,follow_redirects=True,headers=headers,verify=False) as client:
        fallback=None
        for scheme in ('https','http'):
            try:
                r=await client.get(f'{scheme}://{domain}')
                if r.status_code < 400:return r
                fallback=fallback or r
            except Exception: pass
        if fallback is not None:return fallback
    raise RuntimeError('site unreachable')

GATEWAYS={'Zarinpal':['zarinpal','زرین پال'],'IDPay':['idpay'],'PayPing':['payping'],'Saman':['sep.shaparak'],'Behpardakht':['bpm.shaparak','behpardakht'],'Parsian':['pec.shaparak'],'Mellat':['mellat','به پرداخت'],'AsanPardakht':['asanpardakht']}
def signals(text): return [k for k,vs in GATEWAYS.items() if any(v in text.lower() for v in vs)]
def classify(text,payload,business_name='',live_title='',live_h1='',live_description=''):
    """Classify from independent evidence; never reinforce the old category."""
    return classify_fields({
      'business_name':business_name or payload.get('business_name'),
      'seo_title':live_title or payload.get('seo_title'),
      'seo_h1':live_h1 or payload.get('seo_h1'),
      'seo_meta_description':live_description or payload.get('seo_meta_description'),
      'source_hint':' | '.join(str(payload.get(k) or '') for k in
        ('source_hint','source_category','source_category_name','introduction','description')),
      # Legacy product_categories is only a weak hint because older versions
      # generated it with the same flawed tokenizer.
      'product_categories':payload.get('product_categories'), 'body':text,
    })

async def validate_one(row):
    old=row['payload'] or {}
    try: r=await get_page(row['domain'])
    except Exception as e:
        attempts=int(old.get('validation_attempts') or 0)+1; terminal=attempts>=3
        return {'validation_attempts':attempts,'validation_status':'Invalid' if terminal else 'Pending','website_status':f"{'Down' if terminal else 'Retry'} ({str(e)[:120]})",'website_state':'down' if terminal else 'retry','checked_at_utc':now(),'next_validation_at':None if terminal else now()+timedelta(hours=6),'funnel_entry_status':'Ineligible' if terminal else 'Needs Review','funnel_entry_reason':'سایت پس از سه تلاش در دسترس نبود' if terminal else 'تلاش مجدد برای دسترسی به سایت'}
    if r.status_code >= 400:
        restricted=r.status_code in (401,403,429,451); terminal=r.status_code in (404,410)
        return {'validation_status':'Review' if restricted else ('Invalid' if terminal else 'Pending'),
          'website_status':f"{'Restricted' if restricted else 'Down' if terminal else 'Retry'} ({r.status_code})",
          'website_state':'network-restricted' if restricted else ('down' if terminal else 'retry'),
          'checked_at_utc':now(),'next_validation_at':now()+timedelta(hours=24) if restricted else (None if terminal else now()+timedelta(hours=6)),
          'funnel_entry_status':'Needs Review' if restricted else ('Ineligible' if terminal else 'Needs Review'),
          'funnel_entry_reason':'محدودیت دسترسی شبکه؛ نیازمند بررسی از ایران' if restricted else f'پاسخ HTTP {r.status_code}'}
    html=r.text[:600000]; soup=BeautifulSoup(html,'html.parser'); extra_html=[]
    # Contact data often lives outside the homepage. Read at most two same-site
    # informational pages; never submit a form or mutate the merchant site.
    candidates=[]
    for a in soup.find_all('a',href=True):
        label=(a.get_text(' ',strip=True)+' '+a['href']).lower()
        if re.search(r'تماس|درباره|contact|about',label):
            try:
                u=urljoin(str(r.url),a['href']); parsed=urlparse(u)
            except (TypeError,ValueError):
                continue
            if parsed.hostname and parsed.hostname.lower().removeprefix('www.')==row['domain'] and u not in candidates:candidates.append(u)
    if candidates:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT,follow_redirects=True,headers={'User-Agent':'Mozilla/5.0 (compatible; SnappPayLeadVerifier/2.1)'},verify=False) as client:
            async def read_info(url):
                try:
                    x=await client.get(url); return x.text[:300000] if x.status_code<400 else ''
                except Exception:return ''
            extra_html=[x for x in await asyncio.gather(*(read_info(u) for u in candidates[:2])) if x]
    combined_html=' '.join([html,*extra_html]); text=BeautifulSoup(combined_html,'html.parser').get_text(' ',strip=True)
    order=bool(re.search(r'افزودن به سبد|خرید آنلاین|ثبت سفارش|add to cart|checkout',text,re.I))
    phones=list(dict.fromkeys(re.findall(r'(?:\+98|0098|0)?9\d{9}|0\d{2,3}[ -]?\d{7,8}',text)))[:5]
    emails=[x for x in dict.fromkeys(re.findall(r'[\w.+-]+@[\w.-]+\.[a-z]{2,}',text,re.I)) if not re.search(r'example\.|sentry|wixpress|wordpress',x,re.I)][:5]
    address_match=re.search(r'(?:آدرس|نشانی)\s*[:：-]?\s*(.{20,220}?)(?=\s(?:تلفن|تماس|ایمیل|کدپستی)\s*[:：-]|$)',text,re.I)
    infrastructure='WordPress/WooCommerce' if re.search(r'wp-content|woocommerce',html,re.I) else ('Shopify' if re.search(r'cdn\.shopify|shopify-section',html,re.I) else ('PrestaShop' if re.search(r'prestashop',html,re.I) else ''))
    live_title=clean_display_text(soup.title.get_text(' ',strip=True) if soup.title else '',300)
    live_h1=' | '.join(x.get_text(' ',strip=True) for x in soup.find_all('h1')[:3])
    live_desc_tag=soup.find('meta',attrs={'name':re.compile('description',re.I)})
    live_desc=live_desc_tag.get('content','') if live_desc_tag else ''
    cls=classify(text,old,row.get('business_name') or '',live_title,live_h1,live_desc)
    return {'validation_status':'Valid' if order else 'Review','website_status':f'Up ({r.status_code})','website_state':'up','checked_at_utc':now(),'next_validation_at':None,'validation_last_error':None,'owning_vertical':cls.owning_vertical,'super_category_fa':cls.super_category_fa,'category_fa':cls.category_fa,'taxonomy_confidence':cls.confidence,'taxonomy_review_status':cls.review_status,'taxonomy_evidence':list(cls.evidence),'taxonomy_runner_up':cls.runner_up,'taxonomy_model_version':'v2.1-deep-reference','contact_phone':phones[0] if phones else None,'contact_email':emails[0] if emails else None,'website_infra':infrastructure,'phone':phones,'email':emails,'address':address_match.group(1).strip() if address_match else '','payment_gateways':signals(combined_html),'order_evidence':'مسیر سفارش آنلاین' if order else '','enamad_summary':'نشان مشاهده شد' if 'enamad.ir' in combined_html.lower() else 'مشاهده نشد','last_modified_header':r.headers.get('last-modified'),'contact_pages_checked':candidates[:2]}

async def verify_one(row):
    p=row['payload'] or {}
    started=time.monotonic()
    try: r=await get_page(row['domain'])
    except Exception as e:
        attempts=int(p.get('verification_attempts') or 0)+1; terminal=attempts>=3
        # A foreign probe cannot prove that an Iranian site is down. Keep an
        # existing verdict and retry slowly instead of rejecting the lead.
        existing=bool(row.get('verification_status') and row.get('verification_status') not in ('Pending','Retry'))
        result={'verification_attempts':attempts,'verification_refresh_needed':existing,
          'verification_model_version':'v3.0','website_state':'network-restricted','verification_attempted_at':now(),
          'next_verification_at':now()+timedelta(hours=24 if terminal else 6),
          'network_access_status':'نیازمند بررسی از نقطه شبکه ایران','verification_last_error':str(e)[:300]}
        if not row.get('verification_status'): result.update({'verification_status':'Retry','funnel_entry_status':'Needs Review','funnel_entry_reason':'دسترسی از سرور خارجی ناموفق؛ نیازمند بررسی از ایران','priority_tier':'Retry'})
        return result
    if r.status_code >= 400:
        restricted=r.status_code in (401,403,429,451)
        return {'verification_status':'Retry' if restricted else 'Rejected',
          'verification_model_version':'v3.3-http-semantics','verification_refresh_needed':restricted,
          'next_verification_at':now()+timedelta(hours=24) if restricted else None,
          'verified_at_utc':now(),'website_state':'network-restricted' if restricted else 'down',
          'website_status':f"{'Restricted' if restricted else 'Down'} ({r.status_code})",
          'network_access_status':'نیازمند بررسی از نقطه شبکه ایران' if restricted else f'پاسخ HTTP {r.status_code}',
          'funnel_entry_status':'Needs Review' if restricted else 'Ineligible',
          'funnel_entry_reason':'محدودیت دسترسی شبکه؛ نیازمند بررسی از ایران' if restricted else f'سایت پاسخ نامعتبر HTTP {r.status_code} داد'}
    html=r.text[:800000]; soup=BeautifulSoup(html,'html.parser'); text=soup.get_text(' ',strip=True)
    title=clean_display_text(soup.title.get_text(' ',strip=True) if soup.title else '',300)
    desc_tag=soup.find('meta',attrs={'name':re.compile('description',re.I)}); desc=desc_tag.get('content','') if desc_tag else ''
    base_host=(urlparse(str(r.url)).hostname or '').lower().removeprefix('www.')
    internal=[]
    for a in soup.find_all('a',href=True):
        try:
            u=urljoin(str(r.url),a['href']); host=(urlparse(u).hostname or '').lower().removeprefix('www.')
        except (TypeError,ValueError):
            continue
        if host==base_host and u not in internal: internal.append(u)
    product_urls=[u for u in internal if re.search(r'product|محصول|/p/|/shop/|کالا',u,re.I)]
    taxonomy_urls=[u for u in internal if re.search(
        r'product-category|/category/|/categories/|/collections/|/shop/?$|دسته|محصولات',u,re.I
    )]
    cart=bool(re.search(r'cart|basket|سبد|افزودن به سبد',html,re.I)); checkout=bool(re.search(r'checkout|تسویه|پرداخت|ثبت سفارش',html,re.I))
    price_count=len(re.findall(r'(?:تومان|ریال|قیمت|price)',text,re.I)); gateways=signals(html); enamad='enamad.ir' in html.lower()
    product=len(product_urls); mobile=bool(soup.find('meta',attrs={'name':'viewport'})); forms=bool(soup.find('form'))
    canonical=bool(soup.find('link',rel=re.compile('canonical',re.I))); h1_tag=soup.find('h1'); h1=bool(h1_tag); h1_text=h1_tag.get_text(' ',strip=True) if h1_tag else ''
    robots=str((soup.find('meta',attrs={'name':re.compile('robots',re.I)}) or {}).get('content','')).lower(); indexable='noindex' not in robots
    schema_types=sorted(set(re.findall(r'["\']@type["\']\s*:\s*["\']([^"\']+)',html,re.I)))[:10]
    social_count=sum(1 for host in ('instagram.com','linkedin.com','telegram.me','t.me','youtube.com') if host in html.lower())
    sitemap_count=0; sitemap_lastmod=''; sitemap_url=urljoin(str(r.url),'/sitemap.xml')
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10,connect=5),follow_redirects=True,headers={'User-Agent':'SnappPayLeadVerifier/3.0'},verify=False) as client:
            sm=await client.get(sitemap_url)
            if sm.status_code<400:
                body=sm.text[:2000000]; sitemap_count=len(re.findall(r'<loc\b',body,re.I)); mods=re.findall(r'<lastmod>([^<]+)',body,re.I); sitemap_lastmod=max(mods) if mods else ''
    except Exception: pass
    # The homepage of many Iranian stores is mostly banners and gives little
    # taxonomy evidence. Only when that evidence is insufficient, inspect at
    # most two same-domain catalogue pages. This is read-only and bounded, so
    # it improves classification without turning verification into a crawler.
    cls=classify(text,p,row.get('business_name') or '',title,h1_text,desc)
    taxonomy_pages_checked=[]
    if not cls.category_fa:
        candidates=list(dict.fromkeys([*taxonomy_urls,*product_urls]))[:2]
        if candidates:
            async with httpx.AsyncClient(timeout=httpx.Timeout(10,connect=5),follow_redirects=True,
                    headers={'User-Agent':'SnappPayLeadVerifier/3.2'},verify=False) as client:
                async def read_catalog(url):
                    try:
                        page=await client.get(url)
                        if page.status_code>=400:return ''
                        taxonomy_pages_checked.append(str(page.url))
                        return BeautifulSoup(page.text[:500000],'html.parser').get_text(' ',strip=True)
                    except Exception:return ''
                catalogue_text=' '.join(await asyncio.gather(*(read_catalog(u) for u in candidates)))
            if catalogue_text:
                cls=classify(f'{text} {catalogue_text}',p,row.get('business_name') or '',title,h1_text,desc)
    contact=bool(p.get('phone') or p.get('email') or row.get('contact_phone') or row.get('contact_email'))
    seo_breakdown={'https':10 if str(r.url).startswith('https') else 0,'title':15 if title else 0,'description':15 if desc else 0,'h1':10 if h1 else 0,'canonical':10 if canonical else 0,'mobile':10 if mobile else 0,'indexable':10 if indexable else 0,'structured_data':10 if schema_types else 0,'sitemap':10 if sitemap_count else 0}; seo=sum(seo_breakdown.values())
    source_count=len(p.get('source_ids') or [])
    visibility_breakdown={'technical_seo':round(seo*.30),'internal_links':min(20,len(internal)),'catalog':min(20,max(product,sitemap_count)//5),'sitemap':15 if sitemap_count else 0,'social':min(10,social_count*2),'source_diversity':min(5,source_count*2)}; traffic=min(100,sum(visibility_breakdown.values()))
    sales_breakdown={'product':20 if product else 0,'price':15 if price_count else 0,'cart':20 if cart else 0,'checkout':20 if checkout else 0,'gateway':10 if gateways else 0,'enamad':5 if enamad else 0,'contact':5 if contact else 0,'catalog':5 if sitemap_count>=20 or product>=10 else 0}; sales=sum(sales_breakdown.values())
    flow_score=min(100,(20 if product else 0)+(20 if price_count else 0)+(25 if cart else 0)+(25 if checkout else 0)+(10 if mobile else 0)); flow_stage='ورود به پرداخت' if checkout else ('مشاهده سبد' if cart else ('صفحه محصول' if product else 'مسیر خرید پیدا نشد')); flow_issues=[]
    if not product: flow_issues.append('مسیر خرید پیدا نشد')
    if not cart: flow_issues.append('افزودن به سبد کار نمی‌کند')
    if not checkout: flow_issues.append('درگاه پرداخت باز نمی‌شود')
    if not mobile: flow_issues.append('نمایش موبایل نامناسب')
    flow_confidence='زیاد' if checkout and cart and product and price_count else ('متوسط' if cart or checkout or product else 'کم'); status='Verified' if product and (cart or checkout) else ('Partial' if cart or checkout or gateways or product else 'Rejected'); v,s,c,conf=cls.owning_vertical,cls.super_category_fa,cls.category_fa,cls.confidence; score=min(100,round(sales*.60+traffic*.25+(10 if c else 0)+(5 if contact else 0))); tier='P1' if score>=75 and status=='Verified' else 'P2' if score>=55 else 'P3' if score>=35 else 'Low'; ready=status=='Verified' and c and v and s
    quality=sum([20 if status=='Verified' else 10 if status=='Partial' else 0,15 if v and c and s else 0,15 if contact else 0,10 if title and desc else 0,10 if gateways else 0,10 if enamad else 0,10 if mobile else 0,10 if product else 0])
    reason='آماده ورود به فرایند جذب' if ready else ('فروش آنلاین قابل اتکا تشخیص داده نشد' if status=='Rejected' else 'نیازمند تکمیل یا بررسی اطلاعات')
    facts={'http_status':r.status_code,'final_url':str(r.url),'response_ms':round((time.monotonic()-started)*1000),'internal_link_count':len(internal),'product_link_count':product,'price_signal_count':price_count,'sitemap_url_count':sitemap_count,'sitemap_lastmod':sitemap_lastmod,'schema_types':schema_types,'social_link_count':social_count,'cart_detected':cart,'checkout_detected':checkout,'gateways':gateways,'enamad_detected':enamad,'contact_detected':contact,'pages_checked':[str(r.url),sitemap_url,*taxonomy_pages_checked],'taxonomy_pages_checked':taxonomy_pages_checked}
    return {'verification_status':status,'verification_model_version':'v3.3-http-semantics','verification_refresh_needed':False,'next_verification_at':None,'verification_last_error':None,'website_state':'up','website_status':f'Up ({r.status_code})','network_access_status':'قابل دسترسی','checkout_status':'فعال و قابل تکمیل' if checkout else ('فعال اما ناقص' if cart else 'پیدا نشد'),'purchase_flow_stage':flow_stage,'purchase_flow_score':flow_score,'purchase_flow_confidence':flow_confidence,'purchase_flow_issues':' | '.join(flow_issues or ['مشکل خاصی مشاهده نشد']),'verified_at_utc':now(),'priority_score':score,'priority_tier':tier,'seo_score':seo,'traffic_signal_score':traffic,'sales_signal_score':sales,'data_quality_score':quality,'owning_vertical':v,'super_category_fa':s,'category_fa':c,'taxonomy_confidence':conf,'taxonomy_review_status':cls.review_status,'taxonomy_evidence':list(cls.evidence),'taxonomy_runner_up':cls.runner_up,'taxonomy_model_version':'v2.1-deep-reference','funnel_entry_status':'Ready' if ready else ('Ineligible' if status=='Rejected' else 'Needs Review'),'funnel_entry_reason':reason,'seo_title':title[:160],'seo_meta_description':desc[:240],'internal_link_count':len(internal),'product_link_count':product,'sitemap_url_count':sitemap_count,'sitemap_lastmod':sitemap_lastmod,'schema_types':schema_types,'social_count':social_count,'verified_gateway':gateways,'verification_confidence':flow_confidence,'seo_score_breakdown':seo_breakdown,'visibility_score_breakdown':visibility_breakdown,'online_sales_readiness_breakdown':sales_breakdown,'verification_facts':facts}

@app.get('/api/dashboard',dependencies=[Depends(auth_admin)])
def dashboard_data():
    with conn() as c:
        totals=c.execute("""SELECT count(*) total,
          count(*) FILTER(WHERE (first_seen_utc AT TIME ZONE 'Asia/Tehran')::date=(now() AT TIME ZONE 'Asia/Tehran')::date) new_today,
          count(*) FILTER(WHERE funnel_entry_status='Ready') ready,count(*) FILTER(WHERE website_state='up') sites_up,
          count(*) FILTER(WHERE do_not_contact=false AND validation_status='Pending' AND (next_validation_at IS NULL OR next_validation_at<=now())) validation_backlog,
          count(*) FILTER(WHERE do_not_contact=false AND validation_status IN('Valid','Review') AND ((verification_status IS NULL OR verification_status IN('','Pending','Retry')) OR verification_refresh_needed=true) AND (next_verification_at IS NULL OR next_verification_at<=now())) verification_backlog,
          count(*) FILTER(WHERE crm_lead_name IS NOT NULL) crm_synced,
          count(*) FILTER(WHERE (funnel_entry_status='Ready' OR do_not_contact=true OR crm_lead_name IS NOT NULL) AND (crm_sync_status IN('Pending','Retry') OR crm_synced_at IS NULL OR crm_synced_at<updated_at)) crm_pending,
          count(*) FILTER(WHERE verification_status='Verified') verified,
          count(*) FILTER(WHERE NULLIF(btrim(owning_vertical),'') IS NULL OR NULLIF(btrim(super_category_fa),'') IS NULL OR NULLIF(btrim(category_fa),'') IS NULL) taxonomy_missing,
          count(*) FILTER(WHERE NULLIF(btrim(contact_phone),'') IS NOT NULL OR NULLIF(btrim(contact_email),'') IS NOT NULL) contactable,
          count(*) FILTER(WHERE do_not_contact=true) suppressed FROM leads""").fetchone()
        daily=c.execute("""SELECT (first_seen_utc AT TIME ZONE 'Asia/Tehran')::date AS "day",count(*) new_leads
          FROM leads WHERE first_seen_utc>=now()-interval '30 days' GROUP BY 1 ORDER BY 1""").fetchall()
        runs=c.execute("""SELECT job_name,worker_id,coalesce(details->>'source',CASE WHEN job_name='collect' THEN worker_id ELSE job_name END) collector,
          sum(processed) processed,sum(error_count) errors,count(*) runs,max(finished_at) last_run
          FROM job_runs WHERE started_at>=now()-interval '7 days' GROUP BY 1,2,3 ORDER BY 1,3""").fetchall()
        sources=c.execute('SELECT source_id,cursor_value,start_cursor,target_cursor,probed_total,matched_total,new_total,duplicate_total,processed_total,last_range_start,last_range_end,last_status,last_message,failures,lease_owner,lease_until,last_success_at,cycle_count,last_completed_at,updated_at FROM source_state ORDER BY source_id').fetchall()
        tiers=c.execute("SELECT CASE WHEN priority_tier IN('P1','P2','P3','Low','Retry') THEN priority_tier ELSE 'Pending' END label,count(*) value FROM leads GROUP BY 1 ORDER BY 2 DESC").fetchall()
        verticals=c.execute("SELECT CASE WHEN owning_vertical IN('Digital','Fashion','FMCG','Gold','H&B','Home','Services') THEN owning_vertical ELSE 'Unassigned' END label,count(*) value FROM leads GROUP BY 1 ORDER BY 2 DESC LIMIT 12").fetchall()
        activity_daily=c.execute("""SELECT (started_at AT TIME ZONE 'Asia/Tehran')::date AS "day",
          COALESCE(sum(CASE WHEN job_name='collect' THEN processed ELSE 0 END),0) AS collect_processed,
          COALESCE(sum(CASE WHEN job_name='collect' THEN
            CASE WHEN coalesce(details->>'new','') ~ '^[0-9]+$' THEN (details->>'new')::bigint ELSE 0 END
            ELSE 0 END),0) AS collect_new,
          COALESCE(sum(processed) FILTER(WHERE job_name='validate'),0) AS validate,
          COALESCE(sum(processed) FILTER(WHERE job_name='verify'),0) AS verify,
          sum(error_count) AS errors,count(*) AS runs
          FROM job_runs WHERE started_at>=now()-interval '14 days' GROUP BY 1 ORDER BY 1 DESC""").fetchall()
        notifications=c.execute("SELECT notification_id,severity,title,message,occurrences,last_seen_at FROM notifications WHERE status='open' ORDER BY CASE severity WHEN 'critical' THEN 0 ELSE 1 END,last_seen_at DESC LIMIT 30").fetchall()
        source_counts={r['source_id']:r for r in c.execute("SELECT source_id,count(DISTINCT lead_id) unique_leads,count(*) observations,max(last_seen_utc) last_seen FROM lead_sources GROUP BY source_id").fetchall()}
        ssu_stats=c.execute("SELECT count(*) observations,count(DISTINCT lead_id) FILTER(WHERE lead_id IS NOT NULL) unique_leads,count(*) FILTER(WHERE sales_target_status='Eligible - 14d Stalled') eligible FROM ssu_applications").fetchone()
        usage=c.execute("SELECT account_id,sum(invocations) invocations,sum(external_subrequests) external_subrequests,sum(pages_probed) pages_probed,sum(leads_found) leads_found,sum(errors) errors,max(last_seen) last_seen FROM worker_usage WHERE day=current_date GROUP BY account_id ORDER BY account_id").fetchall()
        worker_usage=c.execute("SELECT worker_id,account_id,invocations,external_subrequests,pages_probed,leads_found,errors,last_seen FROM worker_usage WHERE day=current_date ORDER BY account_id,worker_id").fetchall()
        vps_workers=c.execute("""SELECT job_name worker_id,count(*) batches,coalesce(sum(processed),0) processed,
          coalesce(sum(error_count),0) errors,round(coalesce(sum((details->>'duration_seconds')::numeric),0),1) active_seconds,
          round(coalesce(avg((details->>'duration_seconds')::numeric),0),1) avg_batch_seconds,max(finished_at) last_seen
          FROM job_runs WHERE worker_id='vps' AND job_name IN('validate','verify')
            AND (finished_at AT TIME ZONE 'Asia/Tehran')::date=(now() AT TIME ZONE 'Asia/Tehran')::date
          GROUP BY job_name ORDER BY job_name""").fetchall()
    worker_specs=[('collector-1-torob','https://snapp-pay-lead-collector-1.strategysnapppay.workers.dev/health','central'),('compute-2-torob-300001-600000','https://snapp-pay-lead-compute-2.mahdiar-tork.workers.dev/health','secondary')]
    def check_worker(spec):
        worker_id,url,account=spec
        if worker_id=='collector-1-torob':
            return {'worker_id':worker_id,'account':account,'ok':False,'status':'disabled_by_policy','failures':0,'last_error':'حساب تعلیق شده؛ تخصیص کار از سمت ارکستریتور مسدود است'}
        try:
            data=httpx.get(url,timeout=4).json(); return {'worker_id':worker_id,'account':account,'ok':bool(data.get('ok')),'status':data.get('status') or data.get('scheduler') or 'online','last_finished_at':data.get('last_finished_at'),'failures':data.get('failures',0),'last_error':data.get('last_error')}
        except Exception as e: return {'worker_id':worker_id,'account':account,'ok':False,'status':'unreachable','error':str(e)[:100]}
    with ThreadPoolExecutor(max_workers=2) as pool: workers=list(pool.map(check_worker,worker_specs))
    limits=[]; elapsed=max(1,(now()-datetime.combine(now().date(),datetime.min.time(),tzinfo=timezone.utc)).total_seconds()/3600)
    for x in usage:
        used=int(x['invocations'] or 0); rate=round(used/elapsed,1)
        limits.append({**x,'measurement':'orchestrator_observed','hourly_rate':rate,'resets_at':'00:00 UTC','platform_quota_available':False})
    known_source_ids={s['source_id'] for s in sources}
    for source_id,actual in source_counts.items():
        if source_id not in known_source_ids:
            sources.append({'source_id':source_id,'cursor_value':0,'start_cursor':0,'target_cursor':None,'probed_total':actual['observations'],'matched_total':actual['unique_leads'],'new_total':actual['unique_leads'],'duplicate_total':max(0,int(actual['observations'])-int(actual['unique_leads'])),'processed_total':actual['unique_leads'],'last_range_start':None,'last_range_end':None,'last_status':'historical','last_message':'داده قبلاً وارد دیتابیس شده است','failures':0,'lease_owner':None,'lease_until':None,'last_success_at':actual['last_seen'],'cycle_count':0,'last_completed_at':actual['last_seen'],'updated_at':actual['last_seen']})
    source_labels={'torob_shop_ids':'ترب · شناسه فروشگاه','torob_live':'ترب · داده منتقل‌شده','digipay_stores':'دیجی‌پی · فروشگاه‌ها','digipay_featured':'دیجی‌پی · منتخب','mori_assistants':'موری','emalls_shops':'ایمالز · فهرست فروشگاه‌ها','emalls':'ایمالز · داده منتقل‌شده','ssu':'ثبت‌نام ناقص (SSU)','google_keyword_search':'نتیجه جستجوی کلمات کلیدی گوگل'}
    for s in sources:
        s['label_fa']=source_labels.get(s['source_id'],s['source_id']); target=s.get('target_cursor'); cursor=int(s.get('cursor_value') or 0)
        s['remaining']=max(0,int(target)-cursor) if target is not None else None
        s['progress_percent']=round(max(0,min(100,(cursor-int(s.get('start_cursor') or 0))/max(1,int(target)-int(s.get('start_cursor') or 0))*100)),2) if target else None
        s['active']=s['source_id'] in ('torob_shop_ids','mori_assistants','emalls_shops','ssu')
        actual=source_counts.get(s['source_id'],{}); s['unique_leads']=int(actual.get('unique_leads') or 0); s['observations']=int(actual.get('observations') or 0)
        if s['source_id']=='ssu':
            s['probed_total']=int(ssu_stats.get('observations') or 0); s['matched_total']=int(ssu_stats.get('unique_leads') or 0)
            s['target_cursor']=None; s['remaining']=None; s['progress_percent']=None; s['eligible']=int(ssu_stats.get('eligible') or 0)
        s['yield_percent']=round(int(s.get('matched_total') or 0)/max(1,int(s.get('probed_total') or 0))*100,2)
        status=s.get('last_status') or 'inactive'
        s['status_fa']={'ok':'فعال','leased':'در حال پردازش','ready':'آماده اجرا','cycle_complete':'چرخه کامل','backoff':'توقف تطبیقی','paused_policy':'توقف سیاستی','historical':'داده منتقل‌شده','inactive':'تنظیم نشده'}.get(status,status)
        msg=s.get('last_message') or ''
        if s['source_id']=='digipay_stores' and status=='paused_policy': s['status_detail_fa']='منبع حفظ شده است؛ جمع‌آوری خودکار تا دریافت API یا Feed مجاز متوقف می‌ماند.'
        elif s['source_id']=='digipay_stores' and status=='backoff': s['status_detail_fa']='مسیر دیتاسنتر خارجی توسط دیجی‌پی پاسخ داده نمی‌شود؛ تلاش مجدد خودکار با فاصله انجام می‌شود.'
        elif s['source_id']=='torob_shop_ids' and status=='backoff': s['status_detail_fa']='ترب IP دیتاسنتر خارجی را با چالش ربات متوقف کرده؛ Cursor حفظ شده است.'
        elif s['source_id']=='ssu': s['status_detail_fa']=f"همگام‌سازی روزانه CRM/NBO؛ {s.get('eligible',0)} درخواست پس از ۱۴ روز قابل هدف‌گیری است."
        else: s['status_detail_fa']=msg
    alerts=[]
    for w in workers:
        if not w['ok'] and w.get('status')!='disabled_by_policy':
            alerts.append({'level':'critical','title':f"Worker {w['worker_id']} در دسترس نیست",'description':'آخرین health check ناموفق بود.'})
    for s in sources:
        if s['active'] and s.get('last_status')=='backoff': alerts.append({'level':'warning','title':f"منبع {s['label_fa']} در توقف تطبیقی است",'description':s.get('status_detail_fa') or 'تلاش مجدد طبق زمان‌بندی انجام می‌شود.'})
    for r in runs:
        attempts=int(r['processed'] or 0)+int(r['errors'] or 0); r['success_percent']=round(int(r['processed'] or 0)/max(1,attempts)*100,1)
        if attempts and int(r['errors'] or 0)/attempts>.25: alerts.append({'level':'critical','title':f"نرخ خطای {r['job_name']} بالاست",'description':f"{r['errors']} خطا از {attempts} تلاش در ۲۴ ساعت اخیر."})
    vps_state={x['name']:x.get('state',{}) for x in health().get('pipelines',[]) if x['name'] in ('validate','verify')}
    for w in vps_workers: w['status']=(vps_state.get(w['worker_id']) or {}).get('status','idle')
    return {'totals':totals,'daily':daily,'runs':runs,'sources':sources,'tiers':tiers,'verticals':verticals,'activity_daily':activity_daily,'notifications':notifications,'notification_count':len(notifications),'workers':workers,'worker_usage':limits,'worker_usage_detail':worker_usage,'vps_workers':vps_workers,'alerts':alerts,'generated_at':now()}

@app.post('/api/notifications/{notification_id}/read',dependencies=[Depends(auth_admin)])
def read_notification(notification_id:int):
    with conn() as c,c.transaction():
        row=c.execute("SELECT fingerprint FROM notifications WHERE notification_id=%s",(notification_id,)).fetchone()
        if row:
            c.execute("DELETE FROM notifications WHERE fingerprint=%s AND status='resolved'",(row['fingerprint'],))
            c.execute("UPDATE notifications SET status='resolved',resolved_at=now() WHERE notification_id=%s",(notification_id,))
    return {'ok':True}

def lead_where(q='',vertical='',category='',priority='',validation='',verification='',source='',funnel='',ssu_target=''):
    clauses=[];args=[]
    if q: clauses.append("(l.domain ILIKE %s OR l.business_name ILIKE %s)");args.extend([f'%{q}%',f'%{q}%'])
    for col,val in [('owning_vertical',vertical),('category_fa',category),('priority_tier',priority),('validation_status',validation),('verification_status',verification),('funnel_entry_status',funnel)]:
        if val: clauses.append(f'l.{col}=%s');args.append(val)
    if source: clauses.append('EXISTS(SELECT 1 FROM lead_sources s WHERE s.lead_id=l.lead_id AND s.source_id=%s)');args.append(source)
    if ssu_target: clauses.append('l.ssu_sales_target_status=%s');args.append(ssu_target)
    return (' WHERE '+' AND '.join(clauses) if clauses else ''),args

@app.get('/api/leads',dependencies=[Depends(auth_admin)])
def leads(q:str='',vertical:str='',category:str='',priority:str='',validation:str='',verification:str='',source:str='',funnel:str='',ssu_target:str='',page:int=1,limit:int=50,include_options:bool=True):
    limit=max(10,min(limit,200));page=max(1,page);where,args=lead_where(q,vertical,category,priority,validation,verification,source,funnel,ssu_target)
    with conn() as c:
        total=c.execute(f'SELECT count(*) total FROM leads l{where}',args).fetchone()['total']
        rows=c.execute(f"SELECT l.lead_id,l.domain,l.business_name,l.owning_vertical,l.super_category_fa,l.category_fa,l.validation_status,l.verification_status,l.website_state,l.checkout_status,l.priority_score,l.priority_tier,l.seo_score,l.traffic_signal_score,l.sales_signal_score,l.data_quality_score,l.funnel_entry_status,l.ssu_sales_target_status,l.ssu_latest_status,l.contact_phone,l.contact_email,l.province,l.city,l.website_infra,l.first_seen_utc,l.last_seen_utc,coalesce(string_agg(DISTINCT s.source_id,', '),'') sources FROM leads l LEFT JOIN lead_sources s ON s.lead_id=l.lead_id{where} GROUP BY l.lead_id ORDER BY l.priority_score DESC NULLS LAST,l.updated_at DESC LIMIT %s OFFSET %s",[*args,limit,(page-1)*limit]).fetchall()
        opts={}
        if include_options:
            for key,col in [('verticals','owning_vertical'),('categories','category_fa'),('priorities','priority_tier'),('validations','validation_status'),('verifications','verification_status'),('funnels','funnel_entry_status')]: opts[key]=[r['v'] for r in c.execute(f"SELECT DISTINCT {col} v FROM leads WHERE {col} IS NOT NULL AND {col}<>'' ORDER BY 1").fetchall()]
            opts['sources']=[r['v'] for r in c.execute('SELECT DISTINCT source_id v FROM lead_sources ORDER BY 1').fetchall()]
            opts['ssu_targets']=[r['v'] for r in c.execute("SELECT DISTINCT ssu_sales_target_status v FROM leads WHERE ssu_sales_target_status IS NOT NULL ORDER BY 1").fetchall()]
    return {'total':total,'page':page,'limit':limit,'rows':rows,'options':opts}

@app.get('/api/leads.csv',dependencies=[Depends(auth_admin)])
def leads_csv(q:str='',vertical:str='',category:str='',priority:str='',validation:str='',verification:str='',source:str='',funnel:str='',ssu_target:str=''):
    import csv,io
    from fastapi.responses import StreamingResponse
    where,args=lead_where(q,vertical,category,priority,validation,verification,source,funnel,ssu_target)
    query=f"SELECT l.domain,l.business_name,l.owning_vertical,l.super_category_fa,l.category_fa,l.validation_status,l.verification_status,l.website_state,l.checkout_status,l.priority_score,l.priority_tier,l.seo_score,l.traffic_signal_score,l.sales_signal_score,l.data_quality_score,l.funnel_entry_status,l.ssu_sales_target_status,l.ssu_latest_status,l.contact_phone,l.contact_email,l.province,l.city,l.website_infra,l.first_seen_utc,l.last_seen_utc,coalesce(string_agg(DISTINCT s.source_id,', '),'') sources FROM leads l LEFT JOIN lead_sources s ON s.lead_id=l.lead_id{where} GROUP BY l.lead_id ORDER BY l.priority_score DESC NULLS LAST"
    def stream():
        # Server-side cursors require a transaction and keep memory bounded for
        # exports containing tens of thousands of leads.
        with psycopg.connect(DB,row_factory=dict_row,autocommit=False) as c, c.cursor(name='lead_csv_export') as cur:
            cur.execute(query,args); headers=[x.name for x in cur.description]
            out=io.StringIO(); out.write('\ufeff'); csv.writer(out).writerow(headers); yield out.getvalue().encode('utf-8')
            while True:
                rows=cur.fetchmany(1000)
                if not rows: break
                out=io.StringIO(); writer=csv.writer(out); writer.writerows([[r[h] for h in headers] for r in rows]); yield out.getvalue().encode('utf-8')
    return StreamingResponse(stream(),media_type='text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename=snappay-leads.csv'})

@app.get('/admin',response_class=HTMLResponse,dependencies=[Depends(auth_admin)])
def admin(): return Path('/app/dashboard.html').read_text(encoding='utf-8')
