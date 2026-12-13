"""Temporäre Diagnose: was liefert Instagram an einen Server aus?"""
import re, sys, requests
from bs4 import BeautifulSoup
code = sys.argv[1]
UAS = {"mobil": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Mobile Safari/537.36",
       "facebookexternalhit": "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)",
       "googlebot": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"}
URLS = [f"https://www.instagram.com/reel/{code}/", f"https://www.instagram.com/p/{code}/embed/captioned/",
        f"https://www.instagram.com/reel/{code}/embed/captioned/"]
for u in URLS:
    for n, ua in UAS.items():
        try:
            r = requests.get(u, headers={"User-Agent": ua, "Accept-Language": "de-DE,de;q=0.9"}, timeout=30)
        except Exception as e:
            print("FEHLER", u, n, e); continue
        s = BeautifulSoup(r.text, "html.parser")
        og = {m.get("property") or m.get("name"): (m.get("content") or "")[:300] for m in s.find_all("meta") if m.get("property") or m.get("name")}
        cap = s.select_one(".Caption")
        print("=====", u, n, r.status_code, len(r.text), r.url)
        for k in ("og:title", "og:description", "description", "og:image"):
            print(" ", k, "=", og.get(k))
        print("  .Caption:", (cap.get_text("\n", strip=True)[:1500] if cap else None))
        i = r.text.find('"caption"')
        print("  json caption:", r.text[i:i+600] if i >= 0 else None)
