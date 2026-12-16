import os
import httpx

base = "http://127.0.0.1:8000"
headers = {"authorization": f"Bearer {os.environ['WORKER_TOKEN']}"}
print("health", httpx.get(f"{base}/health", timeout=10).status_code)
for worker_id in ("collector-1-torob", "compute-2-torob-300001-600000"):
    response = httpx.get(
        f"{base}/v1/worker/task",
        params={"worker_id": worker_id},
        headers=headers,
        timeout=10,
    )
    print(worker_id, response.status_code, response.json())
