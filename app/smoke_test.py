import os
import httpx

auth = (os.environ["ADMIN_USER"], os.environ["ADMIN_PASSWORD"])
dashboard = httpx.get("http://127.0.0.1:8000/api/dashboard", auth=auth, timeout=30)
dashboard.raise_for_status()
data = dashboard.json()
assert any(source["source_id"] == "ssu" and source["active"] for source in data["sources"])
assert "notifications" in data
assert all("collector" in run for run in data["runs"])
assert all(key in data["totals"] for key in ("verified", "taxonomy_missing", "contactable", "suppressed"))
health = httpx.get("http://127.0.0.1:8000/health", timeout=10)
health.raise_for_status()
assert health.json()["ok"] and all(not task["done"] for task in health.json()["pipelines"])
leads = httpx.get("http://127.0.0.1:8000/api/leads?limit=10&include_options=false", auth=auth, timeout=20)
leads.raise_for_status()
assert leads.json()["rows"] and leads.json()["options"] == {}
with httpx.stream("GET", "http://127.0.0.1:8000/api/leads.csv?priority=P1", auth=auth, timeout=30) as export:
    export.raise_for_status()
    first = next(export.iter_bytes())
    assert first.startswith(b"\xef\xbb\xbf") and b"domain" in first
admin = httpx.get("http://127.0.0.1:8000/admin", auth=auth, timeout=10)
admin.raise_for_status()
assert "300000" in admin.text and "راهنمای شاخص‌ها" not in admin.text
print({"ok": True, "sources": len(data["sources"]), "runs": len(data["runs"]), "notifications": len(data["notifications"])})
