#!/usr/bin/env python3
"""Tell IndexNow search engines (Bing and others) which pages changed most recently."""
import json
import re
from datetime import date
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
cfg = json.loads((ROOT / "config/profile.json").read_text(encoding="utf-8"))
base, key = cfg["site_url"], cfg["indexnow_key"]
sm = (ROOT / "site/sitemap.xml").read_text(encoding="utf-8")
rows = re.findall(r"<loc>(.*?)</loc><lastmod>(.*?)</lastmod>", sm)
today = date.today().isoformat()
urls = [u for u, d in rows if d == today]
if not urls:
    raise SystemExit("IndexNow: no pages changed today")
r = requests.post("https://api.indexnow.org/indexnow", timeout=60, json={
    "host": base.split("//")[1], "key": key, "keyLocation": f"{base}/{key}.txt", "urlList": urls})
print(f"IndexNow: {len(urls)} pages submitted, HTTP {r.status_code}")
