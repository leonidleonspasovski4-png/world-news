# World News - pulls headlines from news sites all over the world.
# Run it:   python world_news.py
# Then open http://localhost:8000 in your browser.
# Uses only built-in Python (nothing to install).

import json
import os
import re
import time
import html
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# (source name, region, RSS feed address)
FEEDS = [
    ("BBC World", "Global", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("Al Jazeera", "Middle East", "https://www.aljazeera.com/xml/rss/all.xml"),
    ("The Guardian", "Europe", "https://www.theguardian.com/world/rss"),
    ("DW", "Europe", "https://rss.dw.com/rdf/rss-en-all"),
    ("France 24", "Europe", "https://www.france24.com/en/rss"),
    ("Euronews", "Europe", "https://www.euronews.com/rss"),
    ("NPR World", "North America", "https://feeds.npr.org/1004/rss.xml"),
    ("New York Times", "North America", "https://rss.nytimes.com/services/xml/rss/nyt/World.xml"),
    ("CBC World", "North America", "https://www.cbc.ca/webfeed/rss/rss-world"),
    ("MercoPress", "South America", "https://en.mercopress.com/rss"),
    ("Buenos Aires Times", "South America", "https://www.batimes.com.ar/feed"),
    ("Africanews", "Africa", "https://www.africanews.com/feed/rss"),
    ("AllAfrica", "Africa", "https://allafrica.com/tools/headlines/rdf/latest/headlines.rdf"),
    ("Times of India", "Asia", "https://timesofindia.indiatimes.com/rssfeeds/296589292.cms"),
    ("CNA", "Asia", "https://www.channelnewsasia.com/rssfeeds/8395884"),
    ("Japan Times", "Asia", "https://www.japantimes.co.jp/feed/"),
    ("SCMP", "Asia", "https://www.scmp.com/rss/91/feed"),
    ("ABC Australia", "Oceania", "https://www.abc.net.au/news/feed/2942460/rss.xml"),
    ("RNZ", "Oceania", "https://www.rnz.co.nz/rss/world.xml"),
    ("Times of Israel", "Middle East", "https://www.timesofisrael.com/feed/"),
]

CACHE_SECONDS = 600  # refresh news every 10 minutes
cache = {"time": 0, "articles": []}


def clean(text):
    """Remove HTML tags and extra spaces from a piece of text."""
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def child_text(item, *names):
    """Find the first matching child tag (ignores XML namespaces)."""
    for child in item:
        tag = child.tag.split("}")[-1]
        if tag in names:
            if tag == "link" and not (child.text or "").strip():
                return child.get("href", "")  # Atom feeds keep the link here
            return child.text or ""
    return ""


def to_timestamp(date_text):
    try:
        return parsedate_to_datetime(date_text).timestamp()
    except Exception:
        pass
    try:  # ISO style dates like 2026-12-18T10:00:00Z
        from datetime import datetime
        return datetime.fromisoformat(date_text.strip().replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0


def fetch_feed(feed):
    name, region, url = feed
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 WorldNews/1.0"})
        with urllib.request.urlopen(request, timeout=10) as response:
            root = ET.fromstring(response.read())
    except Exception as error:
        print(f"  could not load {name}: {error}")
        return []

    articles = []
    for item in root.iter():
        if item.tag.split("}")[-1] not in ("item", "entry"):
            continue
        title = clean(child_text(item, "title"))
        link = child_text(item, "link").strip()
        if not title or not link.startswith("http"):
            continue
        articles.append({
            "title": title,
            "link": link,
            "summary": clean(child_text(item, "description", "summary"))[:280],
            "time": to_timestamp(child_text(item, "pubDate", "published", "updated", "date")),
            "source": name,
            "region": region,
        })
    print(f"  {name}: {len(articles)} stories")
    return articles[:40]


def get_news():
    if time.time() - cache["time"] > CACHE_SECONDS or not cache["articles"]:
        print("Loading news from", len(FEEDS), "sources...")
        with ThreadPoolExecutor(max_workers=10) as pool:
            results = pool.map(fetch_feed, FEEDS)
        articles = [a for feed_articles in results for a in feed_articles]
        articles.sort(key=lambda a: a["time"], reverse=True)
        cache["articles"] = articles
        cache["time"] = time.time()
    return cache["articles"]


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World News</title>
<style>
  :root { --bg:#f6f5f1; --card:#fff; --ink:#1c1c1c; --muted:#6b6b6b; --line:#e3e1da; --accent:#b4321f; }
  @media (prefers-color-scheme: dark) {
    :root { --bg:#141414; --card:#1e1e1e; --ink:#eee; --muted:#9a9a9a; --line:#2e2e2e; --accent:#ff6a52; }
  }
  * { box-sizing:border-box; }
  body { margin:0; font-family: Georgia, "Times New Roman", serif; background:var(--bg); color:var(--ink); }
  header { padding:28px 20px 12px; text-align:center; border-bottom:3px double var(--line); }
  h1 { margin:0; font-size:42px; letter-spacing:1px; }
  .sub { color:var(--muted); font-family:system-ui, sans-serif; font-size:14px; margin-top:6px; }
  .bar { position:sticky; top:0; background:var(--bg); padding:12px 20px; display:flex; flex-wrap:wrap; gap:8px;
         justify-content:center; border-bottom:1px solid var(--line); font-family:system-ui, sans-serif; z-index:2; }
  .bar button { border:1px solid var(--line); background:var(--card); color:var(--ink); padding:7px 14px;
                border-radius:999px; cursor:pointer; font-size:14px; }
  .bar button.on { background:var(--accent); border-color:var(--accent); color:#fff; }
  .bar input { padding:8px 14px; border-radius:999px; border:1px solid var(--line); background:var(--card);
               color:var(--ink); min-width:220px; font-size:14px; }
  main { max-width:1200px; margin:0 auto; padding:20px; display:grid; gap:16px;
         grid-template-columns:repeat(auto-fill, minmax(300px, 1fr)); }
  article { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:16px; }
  article a { color:inherit; text-decoration:none; }
  article a:hover h2 { color:var(--accent); }
  h2 { font-size:19px; line-height:1.3; margin:6px 0 8px; }
  .meta { font-family:system-ui, sans-serif; font-size:12px; color:var(--muted); text-transform:uppercase; letter-spacing:.5px; }
  .meta b { color:var(--accent); }
  p { margin:0; color:var(--muted); font-size:15px; line-height:1.45; }
  .empty { grid-column:1/-1; text-align:center; color:var(--muted); font-family:system-ui, sans-serif; padding:40px; }
</style></head>
<body>
<header><h1>World News</h1><div class="sub" id="status">Loading headlines from around the world...</div></header>
<div class="bar" id="bar"></div>
<main id="list"><div class="empty">Loading...</div></main>
<script>
const REGIONS = ["All","Global","Europe","North America","South America","Africa","Middle East","Asia","Oceania"];
let news = [], region = "All", search = "";

function esc(s) { return s.replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])); }
function ago(t) {
  if (!t) return "";
  const m = Math.round((Date.now()/1000 - t) / 60);
  if (m < 60) return Math.max(m,0) + " min ago";
  if (m < 1440) return Math.round(m/60) + " h ago";
  return Math.round(m/1440) + " d ago";
}
function drawBar() {
  const bar = document.getElementById("bar");
  bar.innerHTML = REGIONS.map(r => `<button class="${r===region?'on':''}" data-r="${r}">${r}</button>`).join("")
    + `<input id="q" placeholder="Search news..." value="${esc(search)}">`;
  bar.querySelectorAll("button").forEach(b => b.onclick = () => { region = b.dataset.r; drawBar(); draw(); });
  const q = document.getElementById("q");
  q.oninput = () => { search = q.value; draw(); };
}
function draw() {
  const words = search.toLowerCase();
  const shown = news.filter(a => (region === "All" || a.region === region) &&
    (!words || (a.title + " " + a.summary + " " + a.source).toLowerCase().includes(words)));
  document.getElementById("list").innerHTML = shown.length ? shown.slice(0, 300).map(a => `
    <article><a href="${esc(a.link)}" target="_blank" rel="noopener">
      <div class="meta"><b>${esc(a.source)}</b> · ${esc(a.region)} · ${ago(a.time)}</div>
      <h2>${esc(a.title)}</h2><p>${esc(a.summary)}</p></a></article>`).join("")
    : `<div class="empty">No stories match.</div>`;
}
async function load() {
  const res = await fetch("/api/news");
  news = await res.json();
  const sources = new Set(news.map(a => a.source)).size;
  document.getElementById("status").textContent =
    `${news.length} stories from ${sources} sources · updated ${new Date().toLocaleTimeString()}`;
  draw();
}
drawBar(); load(); setInterval(load, 10 * 60 * 1000);
</script>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    def do_HEAD(self):
        # Hosting sites send HEAD requests to check the site is alive.
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()

    def do_GET(self):
        if self.path == "/api/news":
            body = json.dumps(get_news()).encode()
            content_type = "application/json"
        else:
            body = PAGE.encode()
            content_type = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass  # keep the terminal quiet


if __name__ == "__main__":
    # Online hosts (like Render) tell us which port to use with PORT.
    # On your own PC it falls back to 8000.
    port = int(os.environ.get("PORT", 8000))
    print(f"World News is running! Open http://localhost:{port}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
