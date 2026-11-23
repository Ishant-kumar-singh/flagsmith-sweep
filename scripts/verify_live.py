import sys
sys.path.insert(0, "sweep")

import requests
from sweep.api import FlagsmithClient
from sweep.scan import ScanConfig, scan_project

BASE = "http://localhost:8000/api/v1/"
token = requests.post(BASE + "auth/login/", json={"email": "admin@example.com", "password": "supersecret123"}).json()["key"]
client = FlagsmithClient(base_url=BASE, token=token)

report = scan_project(client, 1, ScanConfig(project_id=1, repo_root=".", min_age_days=0))

print(f"\n{'flag':<22} {'verdict':<20} evidence")
for f in report.flags:
    print(f"{f.name:<22} {f.verdict.value:<20} {'; '.join(f.evidence)[:80]}")
print("\nusages found:", {k: len(v) for k, v in report.usages.items()})
