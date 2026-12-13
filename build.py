"""Builds the deals web page from the channel's public Telegram page (t.me/s/...).
Runs on GitHub Actions; needs no keys. Keeps up to MAX_DEALS deals in deals.json,
saves each deal's picture under img/, and writes index.html, robots.txt and sitemap.xml."""
import html
import json
import re
import sys
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

import requests

CHANNEL = "bait_hacham_bazol"
SITE_URL = "https://smart-home-deals-il.github.io"
MAX_DEALS = 150
ROOT = Path(__file__).parent
IMG = ROOT / "img"
DATA = ROOT / "deals.json"

TITLE = "דילים לבית ולמטבח מעלי אקספרס | בית חכם בזול"
HEADING = "🏠 דילים לבית ולמטבח מעלי אקספרס"
DESCRIPTION = ("דילים יומיים מעלי אקספרס לבית ולמטבח: ארגון, אחסון, ניקיון וגאדג'טים קטנים. "
               "רק מוצרים עם דירוג גבוה ואלפי קונים, שנשלחים לישראל.")
DISCLOSURE = "הקישורים בדף הם קישורי שותפים. קנייה דרכם לא משנה את המחיר, ועוזרת לנו להמשיך למצוא דילים."
SKIP_LINE = re.compile(r"(שתפו את הערוץ|קישור שותפים|@" + CHANNEL + r")", re.I)
OFF_TOPIC = re.compile(r"(רכב|מכונית|\bcar\b)", re.I)
UA = {"User-Agent": "Mozilla/5.0 (compatible; deals-site-builder)"}


class TextLines(HTMLParser):
    """Turns a post's HTML into plain lines and collects its links."""

    def __init__(self):
        super().__init__()
        self.lines, self.cur, self.links = [], "", []

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self.lines.append(self.cur)
            self.cur = ""
        elif tag == "s":
            self.cur += "במקום "
        elif tag == "a":
            href = dict(attrs).get("href") or ""
            if href.startswith("https://"):
                self.links.append(href)

    def handle_data(self, data):
        self.cur += data

    def close(self):
        super().close()
        self.lines.append(self.cur)
        self.lines = [" ".join(l.split()) for l in self.lines]


def fetch_posts() -> list:
    resp = requests.get(f"https://t.me/s/{CHANNEL}", headers=UA, timeout=30)
    resp.raise_for_status()
    page = resp.text
    posts = []
    for block in re.split(r'<div class="tgme_widget_message_wrap', page)[1:]:
        m_id = re.search(r'data-post="' + CHANNEL + r'/(\d+)"', block, re.I)
        m_text = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', block, re.S)
        if not m_id or not m_text:
            continue
        parser = TextLines()
        parser.feed(m_text.group(1))
        parser.close()
        buy = next((l for l in parser.links if "aliexpress" in l), None)
        if not buy:
            continue  # only deal posts go on the page
        lines = [l for l in parser.lines if l and not SKIP_LINE.search(l)
                 and not l.startswith("🛒") and "aliexpress" not in l]
        m_img = re.search(r"tgme_widget_message_photo_wrap[^>]*background-image:url\('([^']+)'\)", block)
        if not m_img:
            continue  # summaries and text posts stay in the channel only
        m_time = re.search(r'<time[^>]*datetime="([^"]+)"', block)
        posts.append({
            "id": int(m_id.group(1)),
            "lines": lines[:6],
            "buy": buy,
            "photo": m_img.group(1) if m_img else None,
            "at": m_time.group(1) if m_time else None,
        })
    return posts


def save_image(deal: dict) -> None:
    path = IMG / f"{deal['id']}.jpg"
    if path.exists() or not deal.get("photo"):
        return
    try:
        r = requests.get(deal["photo"], headers=UA, timeout=30)
        r.raise_for_status()
        IMG.mkdir(exist_ok=True)
        path.write_bytes(r.content)
    except Exception as exc:
        print(f"picture for {deal['id']} not saved: {exc}")


CSS = """body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Arial,sans-serif;background:#f6f7f9;color:#1d2330}
header{background:#fff;padding:24px 16px;text-align:center;border-bottom:1px solid #e3e6eb}
h1{margin:0 0 8px;font-size:1.6rem}header p{margin:0 auto 16px;max-width:640px;line-height:1.5;color:#4a5262}
.join{display:inline-block;background:#229ed9;color:#fff;text-decoration:none;padding:12px 22px;border-radius:999px;font-weight:600}
main{max-width:1000px;margin:0 auto;padding:16px;display:grid;gap:16px;grid-template-columns:repeat(auto-fill,minmax(230px,1fr))}
article{background:#fff;border-radius:12px;overflow:hidden;border:1px solid #e3e6eb;display:flex;flex-direction:column}
article img{width:100%;aspect-ratio:1;object-fit:cover;background:#eee}
.body{padding:12px;display:flex;flex-direction:column;gap:6px;flex:1}
h2{font-size:1rem;margin:0;line-height:1.35}.body p{margin:0;font-size:.9rem;color:#4a5262;line-height:1.45}
.buy{margin-top:auto;text-align:center;background:#ff6a00;color:#fff;text-decoration:none;padding:9px;border-radius:8px;font-weight:600}
.tg{text-align:center;font-size:.8rem;color:#229ed9}footer{text-align:center;padding:24px 16px;font-size:.85rem;color:#6b7383}"""


def render(deals: list) -> str:
    e = html.escape
    join = f"https://t.me/{CHANNEL}"
    cards = []
    for d in deals:
        img_path = IMG / f"{d['id']}.jpg"
        title = d["lines"][0] if d["lines"] else "דיל מעלי אקספרס"
        img = f'<img src="img/{d["id"]}.jpg" alt="{e(title)}" loading="lazy">' if img_path.exists() else ""
        rest = "".join(f"<p>{e(l)}</p>" for l in d["lines"][1:])
        cards.append(
            f'<article>{img}<div class="body"><h2>{e(title)}</h2>{rest}'
            f'<a class="buy" href="{e(d["buy"])}" rel="sponsored nofollow noopener" target="_blank">לדיל בעלי אקספרס</a>'
            f'<a class="tg" href="{join}/{d["id"]}">לפוסט בטלגרם</a></div></article>')
    if not cards:
        cards.append("<p>הדילים הראשונים יופיעו כאן בקרוב. בינתיים הם מחכים בערוץ בטלגרם.</p>")
    og = f'<meta property="og:image" content="{SITE_URL}/img/{deals[0]["id"]}.jpg">' if deals and (IMG / f"{deals[0]['id']}.jpg").exists() else ""
    updated = datetime.now(timezone.utc).strftime("%d.%m.%Y")
    return f"""<!doctype html>
<html lang="he" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(TITLE)}</title>
<meta name="description" content="{e(DESCRIPTION)}">
<link rel="canonical" href="{SITE_URL}/">
<meta property="og:title" content="{e(TITLE)}">
<meta property="og:description" content="{e(DESCRIPTION)}">
<meta property="og:type" content="website">
{og}
<style>{CSS}</style>
</head>
<body>
<header>
<h1>{e(HEADING)}</h1>
<p>{e(DESCRIPTION)}</p>
<a class="join" href="{join}">להצטרפות לערוץ בטלגרם @{CHANNEL}</a>
</header>
<main>
{chr(10).join(cards)}
</main>
<footer>
<p>{e(DISCLOSURE)}</p>
<p>עודכן לאחרונה: {updated}</p>
<p><a class="join" href="{join}">לכל הדילים החדשים בטלגרם</a></p>
</footer>
</body>
</html>
"""


def main() -> int:
    known = json.loads(DATA.read_text(encoding="utf-8")) if DATA.exists() else []
    try:
        fresh = fetch_posts()
    except Exception as exc:
        print(f"could not read the channel page: {exc}")
        fresh = []
    by_id = {d["id"]: d for d in known}
    for p in fresh:
        by_id[p["id"]] = p
    deals = [d for d in by_id.values()
             if d.get("photo") and not any(OFF_TOPIC.search(l) for l in d["lines"])]
    deals = sorted(deals, key=lambda d: d["id"], reverse=True)[:MAX_DEALS]
    for d in deals:
        save_image(d)
    keep = {f"{d['id']}.jpg" for d in deals}
    if IMG.exists():
        for f in IMG.iterdir():
            if f.name not in keep:
                f.unlink()
    DATA.write_text(json.dumps(deals, ensure_ascii=False, indent=1), encoding="utf-8")
    (ROOT / "index.html").write_text(render(deals), encoding="utf-8")
    (ROOT / ".nojekyll").write_text("", encoding="utf-8")
    (ROOT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n", encoding="utf-8")
    (ROOT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"<url><loc>{SITE_URL}/</loc><lastmod>{datetime.now(timezone.utc).date().isoformat()}</lastmod></url></urlset>\n",
        encoding="utf-8")
    print(f"{len(fresh)} deals read from the channel, {len(deals)} on the page")
    return 0


if __name__ == "__main__":
    sys.exit(main())
