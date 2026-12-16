import os,time,httpx,psycopg,json
from psycopg.rows import dict_row
from urllib.parse import quote
lid='e2e-manager-review-test'; domain='manager-review-test.invalid'; crm_name=''
base=os.environ['CRM_BASE_URL'].rstrip('/'); headers={'Authorization':f"token {os.environ['CRM_API_KEY']}:{os.environ['CRM_API_SECRET']}",'Host':os.environ['CRM_SITE_HOST'],'Content-Type':'application/json'}
try:
 with psycopg.connect(os.environ['DATABASE_URL'],autocommit=True,row_factory=dict_row) as c:
  c.execute("DELETE FROM leads WHERE lead_id=%s OR domain=%s",(lid,domain))
  c.execute("INSERT INTO leads(lead_id,domain,business_name,validation_status,verification_status,website_state,funnel_entry_status,crm_sync_status) VALUES(%s,%s,'تست موقت بررسی مدیر','Valid','Verified','up','Ready','Synced')",(lid,domain))
 with httpx.Client(headers=headers,timeout=20,verify=False) as client:
  r=client.post(base+'/api/resource/CRM Lead',json={'doctype':'CRM Lead','first_name':'تست موقت بررسی مدیر','lead_name':'تست موقت بررسی مدیر','organization':'تست موقت بررسی مدیر','website':'https://'+domain,'custom_leadops_id':lid,'status':'در انتظار بررسی مدیر','custom_manager_review_status':'در انتظار بررسی'}); r.raise_for_status(); crm_name=r.json()['data']['name']
  r=client.put(base+'/api/resource/CRM Lead/'+quote(crm_name,safe=''),json={'custom_manager_review_status':'دسته‌بندی کسب‌وکار نیازمند بررسی'}); r.raise_for_status()
  time.sleep(40)
  with psycopg.connect(os.environ['DATABASE_URL'],row_factory=dict_row) as c: state=c.execute("SELECT validation_status,verification_status,funnel_entry_status,crm_review_action FROM leads WHERE lead_id=%s",(lid,)).fetchone()
  r=client.get(base+'/api/resource/CRM Lead/'+quote(crm_name,safe='')); r.raise_for_status(); crm=r.json()['data']
  print(json.dumps({'postgres':state,'crm':{'status':crm.get('status'),'review':crm.get('custom_manager_review_status'),'note':crm.get('custom_manager_review_note')}},ensure_ascii=False,default=str))
finally:
 try:
  if crm_name:
   with httpx.Client(headers=headers,timeout=20,verify=False) as client: client.delete(base+'/api/resource/CRM Lead/'+quote(crm_name,safe=''))
 except Exception as e: print('crm_cleanup_warning',repr(e))
 with psycopg.connect(os.environ['DATABASE_URL'],autocommit=True) as c: c.execute("DELETE FROM leads WHERE lead_id=%s OR domain=%s",(lid,domain))

