# World News - pulls headlines from news sites all over the world.
# Run it:   python world_news.py
# Then open http://localhost:8000 in your browser.
# Uses only built-in Python (nothing to install).

import json
import os
import re
import time
import threading
import html
import urllib.parse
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
    ("Dawn (Pakistan)", "Asia", "https://www.dawn.com/feeds/home"),
    ("The Hindu (India)", "Asia", "https://www.thehindu.com/news/international/feeder/default.rss"),
    ("Straits Times (Singapore)", "Asia", "https://www.straitstimes.com/news/world/rss.xml"),
    ("Korea Herald", "Asia", "https://www.koreaherald.com/rss/newsAll"),
    ("Bangkok Post (Thailand)", "Asia", "https://www.bangkokpost.com/rss/data/world.xml"),
    ("Daily Maverick (South Africa)", "Africa", "https://www.dailymaverick.co.za/dmrss/"),
    ("Premium Times (Nigeria)", "Africa", "https://www.premiumtimesng.com/feed"),
    ("Mexico News Daily", "North America", "https://mexiconewsdaily.com/feed/"),
    ("The National (UAE)", "Middle East", "https://www.thenationalnews.com/arc/outboundfeeds/rss/?outputType=xml"),
]

CACHE_SECONDS = 600  # refresh news every 10 minutes
# The site's public address, used in share previews and for search engines.
SITE = os.environ.get("SITE_URL", "https://world-news-l7tf.onrender.com").rstrip("/")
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


IMG_IN_TEXT = re.compile(r"""<img[^>]+src=["'](https://[^"']+)""", re.I)


IMG_FILE = re.compile(r"\.(jpe?g|png|webp)(\?|$)", re.I)

# Some sites send a small preview picture, but the same picture also exists in a bigger size.
BIGGER = [
    (re.compile(r"(ichef\.bbci\.co\.uk/(?:ace/standard|news))/\d+/"), r"\1/976/"),       # BBC: 240px -> 976px
    (re.compile(r"(fotos\.perfil\.com/.+?/trim)/\d+/\d+/"), r"\1/1140/641/"),          # Buenos Aires Times
]


def bigger(url):
    for pattern, replacement in BIGGER:
        url = pattern.sub(replacement, url)
    return url


def find_image(item):
    """Find the biggest picture for a story: media tags, an enclosure, or an <img> in the text."""
    best_url, best_size = "", 0
    for child in item.iter():
        tag = child.tag.split("}")[-1]
        url = child.get("url", "")
        if not url.startswith("https://") or tag not in ("thumbnail", "content", "enclosure"):
            continue
        is_image = (child.get("medium") == "image" or child.get("type", "").startswith("image")
                    or tag == "thumbnail" or IMG_FILE.search(url))
        if not is_image:
            continue
        try:
            size = int(child.get("width") or 0)
        except ValueError:
            size = 0
        if not size:  # no width given: full pictures usually beat thumbnails
            size = 200 if tag == "thumbnail" else 800
        if size > best_size:
            best_url, best_size = url, size
    if not best_url:
        match = IMG_IN_TEXT.search(child_text(item, "description", "summary", "encoded"))
        best_url = match.group(1) if match else ""
    return bigger(best_url)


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


# Some news sites block requests that don't look like a normal web browser.
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5",
    "Accept-Language": "en-US,en;q=0.9",
}
feed_status = {}  # source name -> "ok: N stories" or the error, shown at /api/status

# If a site blocks our server, get the same site's stories from news search sites instead:
# Bing News first (it has pictures and the real article links), then Google News for more stories.
BACKUP = {
    "Premium Times (Nigeria)": "premiumtimesng.com",
    "AllAfrica": "allafrica.com",
    "Times of Israel": "timesofisrael.com",
}


def bing_url(site):
    return f"https://www.bing.com/news/search?q=site%3a{site}&format=rss&setlang=en&count=50"


def google_url(site):
    return f"https://news.google.com/rss/search?q=site:{site}+when:2d&hl=en-US&gl=US&ceid=US:en"


def load_xml(url):
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=15) as response:
        return ET.fromstring(response.read())


def read_items(root, name, region, kind="site"):
    """Turn a feed into story dictionaries. kind is "site", "bing" or "google"."""
    articles = []
    for item in root.iter():
        if item.tag.split("}")[-1] not in ("item", "entry"):
            continue
        title = clean(child_text(item, "title"))
        link = child_text(item, "link").strip()
        if not title or not link.startswith("http"):
            continue
        if SPONSORED.search(link):  # skip paid ads dressed up as news
            continue
        summary = short(clean(child_text(item, "description", "summary")))
        image = find_image(item)
        if kind == "google":  # Google adds " - Site Name" to titles and repeats the title as the summary
            title = title.rsplit(" - ", 1)[0]
            summary = ""
        if kind == "bing":
            # Bing links go through bing.com; the real article address is in the "url" part.
            real = urllib.parse.parse_qs(urllib.parse.urlparse(link).query).get("url", [""])[0]
            if real.startswith("http"):
                link = real
            picture = child_text(item, "Image").strip()
            if picture.startswith("http://www.bing.com/th?"):
                image = "https://" + picture[len("http://"):] + "&w=800&h=450&c=14"
        articles.append({
            "title": title,
            "link": link,
            "summary": summary,
            "time": to_timestamp(child_text(item, "pubDate", "published", "updated", "date")),
            "image": image,
            "source": name,
            "region": region,
        })
    return articles


SPONSORED = re.compile(r"/(promoted|sponsored|partner-content|advertorial)s?/", re.I)
LEFTOVER = re.compile(r"\s*(The post .{0,300}? appeared first on .{0,80}?\.?\s*$|Continue reading\W*$|Read more\W*$)", re.I)


def short(text, limit=280):
    """Cut long summaries at a whole word and add "…", instead of stopping mid-word."""
    text = LEFTOVER.sub("", text)  # remove "The post … appeared first on …" and "Read more" leftovers
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",.;:-") + "…"


def same_story(title):
    return re.sub(r"[^a-z0-9]", "", title.lower())[:60]


def fetch_backup(name, region):
    site = BACKUP[name]
    articles, used = [], []
    for kind, url in (("bing", bing_url(site)), ("google", google_url(site))):
        try:
            found = read_items(load_xml(url), name, region, kind)
        except Exception as error:
            print(f"  {name}: {kind} backup failed: {error}")
            continue
        seen = {same_story(a["title"]) for a in articles}
        articles += [a for a in found if same_story(a["title"]) not in seen]
        used.append("Bing News" if kind == "bing" else "Google News")
    if not articles:
        raise RuntimeError("backups failed too")
    # Only 40 stories per source are shown, so keep every story that has a picture.
    with_pics = [a for a in articles if a["image"]]
    without = sorted((a for a in articles if not a["image"]), key=lambda a: a["time"], reverse=True)
    articles = with_pics + without[:max(0, 40 - len(with_pics))]
    articles.sort(key=lambda a: a["time"], reverse=True)
    return articles, " and ".join(used)


def fetch_feed(feed):
    name, region, url = feed
    via = ""
    try:
        articles = read_items(load_xml(url), name, region)
    except Exception as error:
        try:
            if name not in BACKUP:
                raise
            articles, via = fetch_backup(name, region)
        except Exception:
            print(f"  could not load {name}: {error}")
            feed_status[name] = f"error: {error}"
            return []
    pictures = sum(1 for a in articles if a["image"])
    print(f"  {name}: {len(articles)} stories")
    feed_status[name] = f"ok: {len(articles)} stories, {pictures} with pictures" + (f" (through {via})" if via else "")
    return articles[:40]


# --- Grouping: the same event reported by several newsrooms becomes one story ---
# Words that say nothing about which event a headline is about.
STOP_WORDS = set("""a an the and or but of to in on at for from with by as is are was were be been being has have had
it its this that these those than then there their they them he she his her him we our you your i not no
after over into about amid against before during under up down out off new says said say will would could
can may might more most just also how why what who whom when where which while all any some one two three
first last year years day days week weeks month time live latest news report reports update updates video
watch photos opinion analysis explainer explained us u s january february march april may june july august
september october november december today quiz""".split())


def key_words(title):
    """The important words of a headline, cut to 6 letters so "sentenced" and "sentences" match."""
    words = re.findall(r"[a-z0-9]+", title.lower().replace("\u2019", "'").replace("'s ", " "))
    return {w[:6] for w in words
            if w not in STOP_WORDS and (len(w) > 2 or w.isdigit()) and not re.fullmatch(r"(19|20)[0-9][0-9]", w)}


def group_stories(articles):
    """Put headlines about the same event together. The best one leads, the others go in "also"."""
    words = [key_words(a["title"]) for a in articles]
    # How many headlines use each word today: words in many headlines (like "Trump") count for less.
    used = {}
    for ws in words:
        for w in ws:
            used[w] = used.get(w, 0) + 1
    groups = []
    for article, ws in zip(articles, words):
        best, best_score = None, 0
        for group in groups:
            if abs(group["time"] - article["time"]) > 2 * 86400:
                continue
            for other in group["words"]:
                shared = ws & other
                if len(shared) < 3:
                    continue
                score = len(shared) / min(len(ws), len(other))
                weight = sum(1 if used[w] <= 12 else 0.5 for w in shared)
                if score >= 0.6 and weight >= 2.5 and score > best_score:
                    best, best_score = group, score
        if best:
            best["members"].append(article)
            best["words"].append(ws)
        else:
            groups.append({"time": article["time"], "members": [article], "words": [ws]})
    stories = []
    for group in groups:
        # Lead with the newest version that has a picture; one link per newsroom in "also".
        members = sorted(group["members"], key=lambda a: (not a["image"], -a["time"]))
        lead, also, seen = dict(members[0]), [], {members[0]["source"]}
        for m in members[1:]:
            if m["source"] not in seen:
                seen.add(m["source"])
                also.append(m)
        lead["also"] = also
        stories.append(lead)
    stories.sort(key=lambda a: a["time"], reverse=True)
    return stories


refresh_lock = threading.Lock()


def refresh_news():
    """Load all feeds and swap in the new stories. Only one refresh runs at a time."""
    if not refresh_lock.acquire(blocking=False):
        return
    try:
        print("Loading news from", len(FEEDS), "sources...")
        with ThreadPoolExecutor(max_workers=16) as pool:
            results = pool.map(fetch_feed, FEEDS)
        articles = [a for feed_articles in results for a in feed_articles]
        articles.sort(key=lambda a: a["time"], reverse=True)
        stories = group_stories(articles)
        data = json.dumps(stories)
        # The page carries the news inside it, so stories show without a second request.
        page = PAGE.replace("__SITE__", SITE).replace("__NEWS_DATA__", data.replace("</", "<\\/"))
        cache.update(articles=stories, json=data.encode(), page=page.encode(), time=time.time())
    finally:
        refresh_lock.release()


def get_news():
    if not cache["articles"]:
        refresh_news()  # the very first visit has to wait once
        while not cache["articles"] and refresh_lock.locked():
            time.sleep(0.2)  # another visitor's request is already loading it
    elif time.time() - cache["time"] > CACHE_SECONDS:
        # Old news is still fine to show: send it now and fetch fresh news in the background.
        threading.Thread(target=refresh_news, daemon=True).start()
    return cache["articles"]


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World News: headlines from every continent</title>
<meta name="description" content="The latest world headlines from nearly 30 newsrooms on every continent, in one place. Filter by region or newsroom, updated every 10 minutes.">
<link rel="canonical" href="__SITE__/">
<meta name="theme-color" content="#faf8f3" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#131312" media="(prefers-color-scheme: dark)">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="manifest" href="/site.webmanifest">
<meta property="og:type" content="website">
<meta property="og:site_name" content="World News">
<meta property="og:title" content="World News: headlines from every continent">
<meta property="og:description" content="The latest headlines from nearly 30 newsrooms around the world, in one place.">
<meta property="og:url" content="__SITE__/">
<meta property="og:image" content="__SITE__/og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="World News: the latest headlines from nearly 30 newsrooms around the world">
<meta name="twitter:card" content="summary_large_image">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,300..900&family=Schibsted+Grotesk:wght@400..800&family=IBM+Plex+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
  :root {
    --paper:#faf8f3; --surface:#ffffff; --ink:#111111; --ink-2:#4a4a4a; --rule:#dedad0;
    --accent:#dc2626; --accent-ink:#ffffff; --chip:#f0ede4; --ink-3:#736b5f; --edge:#8f897d;
    --ease:cubic-bezier(0.22, 1, 0.36, 1);
    --serif:"Fraunces", Georgia, "Times New Roman", serif;
    --sans:"Schibsted Grotesk", system-ui, -apple-system, "Segoe UI", sans-serif;
    --mono:"IBM Plex Mono", ui-monospace, "Cascadia Mono", Consolas, monospace;
  }
  /* Dark colors: used when the toggle says dark, or when the device prefers dark and no choice was made. */
  :root[data-theme="dark"] { --paper:#131312; --surface:#1b1b1a; --ink:#ece9e2; --ink-2:#a8a59d; --rule:#2e2d2a;
          --accent:#ff5a5f; --accent-ink:#131312; --chip:#24231f; --ink-3:#8f897f; --edge:#6b6760; color-scheme:dark; }
  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) { --paper:#131312; --surface:#1b1b1a; --ink:#ece9e2; --ink-2:#a8a59d; --rule:#2e2d2a;
            --accent:#ff5a5f; --accent-ink:#131312; --chip:#24231f; --ink-3:#8f897f; --edge:#6b6760; color-scheme:dark; }
  }
  .theme { display:inline-flex; align-items:center; justify-content:center; width:44px; height:44px; margin:-12px -12px -12px 0;
           border:0; border-radius:8px; background:transparent; color:var(--ink); cursor:pointer; touch-action:manipulation;
           transition:background-color 160ms var(--ease); }
  .theme:hover { background:var(--chip); }
  .theme svg { width:20px; height:20px; }
  .theme .sun { display:none; }
  .is-dark .theme .sun { display:block; }
  .is-dark .theme .moon { display:none; }
  .right { display:inline-flex; align-items:center; gap:16px; }
  * { box-sizing:border-box; }
  html { -webkit-text-size-adjust:100%; scroll-padding-top:96px; }
  body { margin:0; min-height:100dvh; background:var(--paper); color:var(--ink);
         font:400 16px/1.6 var(--sans); }
  a { color:inherit; text-decoration:none; }
  :focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
  .wrap { max-width:1240px; margin:0 auto; padding:0 24px; }

  /* Masthead */
  .masthead { border-bottom:1px solid var(--ink); }
  .dateline { display:flex; justify-content:space-between; gap:16px; padding:12px 0;
              font:500 13px var(--mono); color:var(--ink-2); border-bottom:1px solid var(--rule); }
  .live { display:inline-flex; align-items:center; gap:8px; }
  .dot { width:8px; height:8px; border-radius:50%; background:var(--accent); }
  h1 { font-family:var(--serif); font-weight:900; font-size:clamp(48px, 9vw, 112px); line-height:.95;
       font-variation-settings:"opsz" 144; letter-spacing:-0.03em; word-spacing:.06em; text-align:center; margin:24px 0 8px; }
  .tagline { text-align:center; margin:0 0 20px; color:var(--ink-2); font:300 20px/1.4 var(--serif); font-variation-settings:"opsz" 24; }

  /* Sticky filter bar */
  .bar { position:sticky; top:0; z-index:5; background:var(--paper);
         border-bottom:1px solid var(--rule); }
  .bar .wrap { display:flex; flex-wrap:wrap; align-items:center; gap:8px; padding-top:12px; padding-bottom:12px; }
  .chips { display:flex; flex-wrap:wrap; gap:8px; flex:1 1 auto; }
  .chip { min-height:44px; padding:0 12px; border:1px solid var(--edge); background:transparent; color:var(--ink);
          font:500 15px var(--sans); border-radius:8px; cursor:pointer; touch-action:manipulation;
          transition:background-color 160ms var(--ease), color 160ms var(--ease), border-color 160ms var(--ease); }
  .chip:hover { background:var(--chip); }
  .chip[aria-pressed="true"] { font-weight:700; background:var(--accent); border-color:var(--accent); color:var(--accent-ink); }
  .search { position:relative; flex:1 1 220px; min-width:200px; max-width:320px; }
  .search label { position:absolute; width:1px; height:1px; overflow:hidden; clip:rect(0 0 0 0); }
  .search svg { position:absolute; left:12px; top:50%; transform:translateY(-50%); width:18px; height:18px;
                color:var(--ink-2); pointer-events:none; }
  .search input { width:100%; min-height:44px; padding:0 16px 0 40px; border:1px solid var(--edge);
                  border-radius:10px; background:var(--surface); color:var(--ink); font:400 16px var(--sans); }
  .search input::placeholder { color:var(--ink-3); }

  .toolbar { display:flex; align-items:center; justify-content:space-between; gap:16px; padding:16px 0 0; }
  .status { font:400 13px var(--mono); color:var(--ink-3); font-variant-numeric:tabular-nums; }
  .src-btn, .small-btn { display:inline-flex; align-items:center; gap:8px; min-height:44px; padding:0 16px; flex:none;
            border:1px solid var(--edge); border-radius:8px; background:transparent; color:var(--ink);
            font:500 15px var(--sans); white-space:nowrap; cursor:pointer; touch-action:manipulation;
            transition:background-color 160ms var(--ease); }
  .src-btn:hover, .src-btn[aria-expanded="true"], .small-btn:hover { background:var(--chip); }
  .src-btn svg { width:16px; height:16px; color:var(--ink-3); transition:transform 160ms var(--ease); }
  .src-btn[aria-expanded="true"] svg { transform:rotate(180deg); }
  .src-btn .count { color:var(--accent); }
  .small-btn { min-height:36px; padding:0 12px; font-size:14px; }
  .src-panel { margin-top:12px; padding:20px; border:1px solid var(--rule); border-radius:12px; background:var(--surface); }
  .src-head { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:12px 16px;
              margin-bottom:16px; font-size:14px; color:var(--ink-3); }
  .src-actions { display:flex; gap:8px; }
  .src-groups { display:grid; grid-template-columns:repeat(auto-fill, minmax(240px, 1fr)); gap:20px 32px; }
  .src-group { border:0; margin:0; padding:0; min-width:0; }
  .src-group legend { padding:0; margin-bottom:4px; font-size:14px; font-weight:700; color:var(--ink); }
  .src { display:flex; align-items:center; gap:12px; min-height:40px; font-size:15px; cursor:pointer; }
  .src input { width:18px; height:18px; margin:0; flex:none; accent-color:var(--accent); cursor:pointer; }
  .src .n { margin-left:auto; font:400 13px var(--mono); color:var(--ink-3); font-variant-numeric:tabular-nums; }

  /* Lead story */
  .lead { display:grid; grid-template-columns:1.4fr 1fr; gap:32px; padding:24px 0 32px;
          border-bottom:1px solid var(--ink); }
  .lead .pic { aspect-ratio:16/10; }
  .lead h2 { font-weight:700; font-size:clamp(34px, 3.8vw, 52px); line-height:1.04; margin:12px 0 16px; letter-spacing:-0.025em; text-wrap:balance; }
  .lead h2.long { font-size:clamp(28px, 2.8vw, 38px); line-height:1.1; letter-spacing:-0.015em; }
  .lead p { font-size:18px; line-height:1.55; color:var(--ink-2); max-width:60ch; }

  /* Grid */
  .grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(280px, 1fr));
          gap:0 32px; padding:8px 0 32px; }
  .story { padding:24px 0; border-bottom:1px solid var(--rule); }
  .story a, .lead a { display:block; cursor:pointer; }
  .pic { width:100%; aspect-ratio:16/9; overflow:hidden; background:var(--chip); margin-bottom:16px; }
  .pic img { width:100%; height:100%; object-fit:cover; display:block; }
  .kicker { font:400 12px/1.5 var(--mono); color:var(--ink-3); }
  .kicker b { font:700 14px var(--sans); color:var(--ink); }
  .kicker .dot { display:inline-block; width:6px; height:6px; margin:0 8px 2px 0; vertical-align:middle; }
  h2, h3 { font-family:var(--serif); font-weight:600; color:var(--ink); }
  h3 { font-weight:500; font-size:24px; line-height:1.18; margin:8px 0; letter-spacing:-0.01em; text-wrap:balance; }
  a:hover h2, a:hover h3 { text-decoration:underline; text-decoration-thickness:2px; text-underline-offset:4px; }
  .story p { margin:0; color:var(--ink-2); font-size:16px; line-height:1.5;
             display:-webkit-box; -webkit-line-clamp:3; -webkit-box-orient:vertical; overflow:hidden; }

  .also { margin-top:12px; font-size:14px; line-height:1.5; color:var(--ink-3); }
  .also a { color:var(--ink); font-weight:500; text-decoration:underline; text-decoration-color:var(--edge);
            text-underline-offset:3px; transition:text-decoration-color 160ms var(--ease); }
  .also a:hover { text-decoration-color:var(--ink); }
  .story .also a, .lead .also a { display:inline; }
  .compare-btn { display:block; margin-top:8px; padding:6px 12px; min-height:36px; border:1px solid var(--edge); border-radius:8px;
    background:transparent; color:var(--ink); font:500 14px var(--sans); cursor:pointer; transition:background .2s var(--ease), border-color .2s var(--ease); }
  .compare-btn:hover { background:var(--chip); border-color:var(--ink); }
  .compare-btn:focus-visible, .cmp button:focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
  .cmp { width:min(760px, calc(100% - 32px)); max-height:min(86vh, 900px); padding:0; border:1px solid var(--rule); border-radius:16px;
    background:var(--paper); color:var(--ink); overflow:auto; overscroll-behavior:contain; }
  .cmp::backdrop { background:rgba(10,10,10,.55); }
  .cmp[open] { animation:cmpIn .25s var(--ease); }
  @keyframes cmpIn { from { opacity:0; transform:translateY(12px); } to { opacity:1; transform:none; } }
  .cmp-head { position:sticky; top:0; z-index:1; display:flex; justify-content:space-between; align-items:flex-start; gap:16px;
    padding:24px 28px 16px; background:var(--paper); border-bottom:1px solid var(--ink); }
  .cmp-head h2 { margin:0; font:700 clamp(24px, 4vw, 32px)/1.1 var(--serif); letter-spacing:-0.01em; }
  .cmp-meta { margin-top:6px; font:400 13px var(--mono); color:var(--ink-3); }
  .cmp-actions { display:flex; gap:8px; flex-shrink:0; }
  .cmp-list { list-style:none; margin:0; padding:0 28px 12px; }
  .cmp-row { padding:20px 0; border-bottom:1px solid var(--rule); }
  .cmp-row:last-child { border-bottom:0; }
  .cmp-row a { color:inherit; text-decoration:none; }
  .cmp-row h3 { margin:6px 0 0; font:500 22px/1.25 var(--serif); }
  .cmp-row a:hover h3 { text-decoration:underline; text-decoration-thickness:1px; text-underline-offset:4px; }
  .cmp-row p { margin:8px 0 0; color:var(--ink-2); font-size:15px; line-height:1.5; }
  .first { margin-left:8px; padding:2px 8px; border-radius:6px; background:var(--accent); color:#fff;
    font:700 11px var(--sans); letter-spacing:.04em; text-transform:uppercase; }
  .is-dark .first { color:#131312; }  /* dark text reads better on the brighter dark-mode red */
  .more-wrap { display:flex; justify-content:center; padding:0 0 64px; }
  .more { padding:0 24px; }
  .foot { display:flex; flex-wrap:wrap; justify-content:space-between; gap:8px 24px; }
  .foot a, .about a { color:var(--ink); text-decoration:underline; text-decoration-color:var(--edge); text-underline-offset:3px; }
  .foot a:hover, .about a:hover { text-decoration-color:var(--ink); }
  .about-top { display:flex; justify-content:space-between; align-items:center; padding:16px 0; border-bottom:1px solid var(--ink); }
  .about-top .name { font:900 28px var(--serif); letter-spacing:-0.02em; text-decoration:none; }
  .about { max-width:720px; padding:48px 0 64px; }
  .about h1 { text-align:left; font-size:clamp(40px, 6vw, 64px); margin:0 0 16px; }
  .about .lede { font:300 22px/1.45 var(--serif); color:var(--ink-2); margin:0 0 40px; }
  .about h2 { font-size:28px; font-weight:600; margin:40px 0 12px; }
  .about li { margin:8px 0; }
  .about .regions { display:grid; grid-template-columns:repeat(auto-fill, minmax(200px, 1fr)); gap:24px 32px; }
  .about .regions h3 { font:700 14px var(--sans); margin:0 0 4px; }
  .about .regions ul { list-style:none; padding:0; margin:0; }
  .about .regions li { margin:4px 0; }
  .empty { grid-column:1/-1; text-align:center; color:var(--ink-2); padding:64px 0; }
  .skel { height:220px; margin:24px 0; background:var(--chip); }
  .fade { animation:in 400ms var(--ease) both; }
  @keyframes in { from { opacity:0; transform:translateY(6px); } to { opacity:1; transform:none; } }

  footer { border-top:1px solid var(--ink); padding:24px 0 40px; font-size:14px; color:var(--ink-2); }

  @media (max-width: 640px) {
    .tagline { font-size:17px; }
    .src { min-height:44px; }
    .src-panel { padding:16px; }
    .cmp { width:100%; max-width:none; max-height:92vh; margin:auto 0 0; border-radius:16px 16px 0 0; }
    .cmp-head { flex-direction:column; padding:20px 16px 12px; }
    .cmp-list { padding:0 16px 24px; }
    .cmp-row h3 { font-size:19px; }
    .bar { position:static; }
    html { scroll-padding-top:0; }
    .live { display:none; }
    .chip { padding:0 14px; }
    h3 { font-size:22px; }
  }
  @media (max-width: 860px) {
    .lead { grid-template-columns:1fr; gap:16px; }
    .wrap { padding:0 16px; }
    .search { flex:1 1 100%; max-width:none; }
  }
  .to-top { position:fixed; right:24px; bottom:24px; z-index:6; width:48px; height:48px; border-radius:12px;
            display:flex; align-items:center; justify-content:center; border:1px solid var(--edge);
            background:var(--surface); color:var(--ink); cursor:pointer; touch-action:manipulation;
            box-shadow:0 8px 24px rgba(0,0,0,.08); opacity:0; visibility:hidden; transform:translateY(8px);
            transition:opacity 180ms var(--ease), transform 180ms var(--ease), visibility 180ms, background-color 160ms var(--ease); }
  .is-dark .to-top { box-shadow:none; }
  .to-top.show { opacity:1; visibility:visible; transform:none; }
  .to-top:hover { background:var(--chip); }
  .to-top svg { width:22px; height:22px; }
  @media (max-width: 640px) { .to-top { right:16px; bottom:16px; } }
  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { animation:none !important; transition:none !important; }
  }
</style>
<script>
  // Use the light/dark choice saved last time (before the page draws, so it doesn't flash).
  try { const t = localStorage.getItem("theme"); if (t === "light" || t === "dark") document.documentElement.dataset.theme = t; } catch (e) {}
</script>
</head>
<body>
<header class="masthead"><div class="wrap">
  <div class="dateline"><span id="today"></span><span class="right">
    <span class="live"><span class="dot" aria-hidden="true"></span>Live from every continent</span>
    <button class="theme" id="theme" type="button" aria-label="Switch to dark mode">
      <svg class="moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>
      <svg class="sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>
    </button>
  </span></div>
  <h1>World News</h1>
  <p class="tagline">The latest headlines from nearly 30 newsrooms around the world, in one place</p>
</div></header>

<nav class="bar" aria-label="Filter stories"><div class="wrap">
  <div class="chips" id="chips"></div>
  <div class="search">
    <label for="q">Search news</label>
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>
    <input id="q" type="search" placeholder="Search stories" autocomplete="off">
  </div>
</div></nav>

<main class="wrap">
  <div class="toolbar">
    <div class="status" id="status" aria-live="polite">Loading the latest headlines</div>
    <button class="src-btn" id="srcBtn" type="button" aria-expanded="false" aria-controls="srcPanel">Sources<span class="count" id="srcCount"></span>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>
    </button>
  </div>
  <div class="src-panel" id="srcPanel" hidden>
    <div class="src-head"><span>Untick a newsroom to hide its stories. Your choice is saved on this device.</span>
      <span class="src-actions"><button class="small-btn" id="srcAll" type="button">Show all</button><button class="small-btn" id="srcNone" type="button">Hide all</button></span></div>
    <div class="src-groups" id="srcList"></div>
  </div>
  <section id="lead"></section>
  <section class="grid" id="list"><div class="skel"></div><div class="skel"></div><div class="skel"></div></section>
  <div class="more-wrap"><button class="src-btn more" id="more" type="button" hidden>Show more stories</button></div>
</main>

<button class="to-top" id="toTop" type="button" aria-label="Back to top" title="Back to top">
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7"/></svg>
</button>

<dialog class="cmp" id="compare" aria-labelledby="cmpTitle">
  <div class="cmp-head">
    <div>
      <h2 id="cmpTitle">How the world reported it</h2>
      <div class="cmp-meta" id="cmpMeta"></div>
    </div>
    <div class="cmp-actions">
      <button class="src-btn" id="cmpCopy" type="button">Copy link</button>
      <button class="src-btn cmp-x" id="cmpClose" type="button" aria-label="Close">Close</button>
    </div>
  </div>
  <ol class="cmp-list" id="cmpList"></ol>
</dialog>

<footer><div class="wrap foot">Headlines link to the original publishers. Updated every 10 minutes.<a href="/about">About this site</a></div></footer>

<script>window.NEWS = __NEWS_DATA__;</script>
<script>
// Light/dark toggle: remembers the choice; without one, follows the device setting.
const root = document.documentElement, themeBtn = document.getElementById("theme");
const deviceDark = window.matchMedia("(prefers-color-scheme: dark)");
function showTheme() {
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : deviceDark.matches;
  root.classList.toggle("is-dark", dark);
  themeBtn.setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
  themeBtn.title = dark ? "Light mode" : "Dark mode";
}
themeBtn.addEventListener("click", () => {
  root.dataset.theme = root.classList.contains("is-dark") ? "light" : "dark";
  try { localStorage.setItem("theme", root.dataset.theme); } catch (e) {}
  showTheme();
});
deviceDark.addEventListener("change", showTheme);
showTheme();

// Back to top: appears after you scroll down; takes you to the top and puts keyboard focus on the filters.
const toTop = document.getElementById("toTop");
window.addEventListener("scroll", () => toTop.classList.toggle("show", window.scrollY > 600), { passive: true });
toTop.addEventListener("click", () => {
  window.scrollTo(0, 0);  // instant, like the region buttons (smooth scrolling sometimes didn't run)
  document.querySelector('.chip[aria-pressed="true"]').focus({ preventScroll: true });
});

// Source filter: people can hide newsrooms they don't want. The hidden list is saved in this browser.
let hidden = new Set();
try { hidden = new Set(JSON.parse(localStorage.getItem("hiddenSources") || "[]")); } catch (e) {}
const srcBtn = document.getElementById("srcBtn"), srcPanel = document.getElementById("srcPanel"), srcList = document.getElementById("srcList");
function saveHidden() { try { localStorage.setItem("hiddenSources", JSON.stringify([...hidden])); } catch (e) {} }
function drawSources() {
  const groups = {};
  everything().forEach(a => { const g = groups[a.region] = groups[a.region] || {}; g[a.source] = (g[a.source] || 0) + 1; });
  srcList.innerHTML = REGIONS.filter(r => groups[r]).map(r =>
    '<fieldset class="src-group"><legend>' + r + '</legend>' + Object.keys(groups[r]).sort().map(s =>
      '<label class="src"><input type="checkbox" value="' + esc(s) + '"' + (hidden.has(s) ? "" : " checked") + '>' +
      '<span>' + esc(s) + '</span><span class="n">' + groups[r][s] + '</span></label>').join("") + '</fieldset>').join("");
  showCount();
}
function showCount() {
  srcList.querySelectorAll("input").forEach(c => { c.checked = !hidden.has(c.value); });
  const off = [...new Set(everything().map(a => a.source))].filter(s => hidden.has(s)).length;
  document.getElementById("srcCount").textContent = off ? " · " + off + " hidden" : "";
}
function openSources(open) {
  srcPanel.hidden = !open;
  srcBtn.setAttribute("aria-expanded", String(open));
}
srcBtn.addEventListener("click", () => openSources(srcPanel.hidden));
srcPanel.addEventListener("keydown", e => { if (e.key === "Escape") { openSources(false); srcBtn.focus(); } });
srcList.addEventListener("change", e => {
  if (e.target.checked) hidden.delete(e.target.value); else hidden.add(e.target.value);
  saveHidden(); showCount(); limit = PAGE_SIZE; draw();
});
document.getElementById("srcAll").addEventListener("click", () => { hidden.clear(); saveHidden(); showCount(); limit = PAGE_SIZE; draw(); });
document.getElementById("srcNone").addEventListener("click", () => {
  everything().forEach(a => hidden.add(a.source)); saveHidden(); showCount(); limit = PAGE_SIZE; draw();
});

const REGIONS =["All","Global","Europe","North America","South America","Africa","Middle East","Asia","Oceania"];
let news = [], region = "All", search = "", timer;
// Each story can carry other newsrooms' versions of the same event in "also".
function everything() { return news.flatMap(s => [s].concat(s.also || [])); }
// Pick the version to show: skip hidden newsrooms, match the region and the search words.
function pick(story, words) {
  const versions = [story].concat(story.also || []).filter(m => !hidden.has(m.source));
  const inRegion = region === "All" ? versions : versions.filter(m => m.region === region);
  if (!inRegion.length) return null;
  if (words && !versions.some(m => (m.title + " " + m.summary + " " + m.source).toLowerCase().includes(words))) return null;
  const lead = inRegion[0];
  return Object.assign({}, lead, { others: versions.filter(m => m !== lead), key: story.link });
}
function alsoLine(a) {
  if (!a.others.length) return "";
  const links = a.others.slice(0, 4).map(m =>
    '<a href="' + esc(m.link) + '" target="_blank" rel="noopener" title="' + esc(m.title) + '">' + esc(m.source) + '</a>');
  const extra = a.others.length - links.length;
  const list = extra > 0 ? links.join(", ") + " and " + extra + " more"
    : links.length > 1 ? links.slice(0, -1).join(", ") + " and " + links[links.length - 1] : links[0];
  return '<div class="also">Also covered by ' + list +
    '<button class="compare-btn" type="button" data-key="' + esc(a.key) + '">Compare ' + (a.others.length + 1) + ' headlines</button></div>';
}

// --- Compare: every newsroom's headline for one story, side by side ---
const cmp = document.getElementById("compare");
function storyId(link) {  // a short, stable id for share links
  let h = 5381;
  for (let i = 0; i < link.length; i++) h = (h * 33 + link.charCodeAt(i)) % 2147483647;
  return h.toString(36);
}
function openCompare(story, opener) {
  const versions = [story].concat(story.also || []).filter(m => !hidden.has(m.source))
    .sort((a, b) => (a.time || 0) - (b.time || 0));
  if (versions.length < 2) return;
  const regions = new Set(versions.map(m => m.region));
  document.getElementById("cmpMeta").textContent =
    versions.length + " newsrooms · " + regions.size + (regions.size === 1 ? " region" : " regions") + " · oldest first";
  document.getElementById("cmpList").innerHTML = versions.map((m, i) =>
    '<li class="cmp-row">' +
      '<div class="kicker"><b>' + esc(m.source) + '</b> · ' + esc(m.region) + ' · ' + ago(m.time) +
        (i === 0 ? '<span class="first">First to report</span>' : '') + '</div>' +
      '<a href="' + esc(m.link) + '" target="_blank" rel="noopener"><h3>' + esc(m.title) + '</h3></a>' +
      (m.summary ? '<p>' + esc(m.summary) + '</p>' : '') +
    '</li>').join("");
  document.getElementById("cmpCopy").textContent = "Copy link";
  cmp.dataset.id = storyId(story.link);
  history.replaceState(null, "", "#compare-" + cmp.dataset.id);
  cmp.opener = opener || null;
  if (!cmp.open) cmp.showModal();
  cmp.scrollTop = 0;
}
document.addEventListener("click", e => {
  const b = e.target.closest(".compare-btn"); if (!b) return;
  const story = news.find(s => s.link === b.dataset.key);
  if (story) openCompare(story, b);
});
document.getElementById("cmpClose").addEventListener("click", () => cmp.close());
cmp.addEventListener("click", e => { if (e.target === cmp) cmp.close(); });  // a click outside the box closes it
cmp.addEventListener("close", () => {
  history.replaceState(null, "", location.pathname + location.search);
  if (cmp.opener && document.contains(cmp.opener)) cmp.opener.focus();
});
document.getElementById("cmpCopy").addEventListener("click", async e => {
  const url = location.origin + "/#compare-" + cmp.dataset.id;
  try { await navigator.clipboard.writeText(url); e.target.textContent = "Link copied"; }
  catch (err) { prompt("Copy this link:", url); }
});
function openFromLink() {  // a shared link like /#compare-abc12 opens that comparison
  const m = location.hash.match(/^#compare-([a-z0-9]+)$/);
  if (!m) return;
  const story = news.find(s => storyId(s.link) === m[1]);
  if (story) openCompare(story); else history.replaceState(null, "", location.pathname + location.search);
}
window.addEventListener("hashchange", openFromLink);  // a compare link opened while the site is already showing

function esc(s) { return String(s || "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])); }
function ago(t) {
  if (!t) return "";
  const m = Math.round((Date.now()/1000 - t) / 60);
  if (m < 60) return Math.max(m, 1) + " min ago";
  if (m < 1440) return Math.round(m/60) + " h ago";
  return Math.round(m/1440) + " d ago";
}
function pic(a, minWidth) {
  if (!a.image || a.image.indexOf("https://") !== 0) return "";
  // Hide pictures that fail to load or are too small to look sharp.
  return '<div class="pic"><img src="' + esc(a.image) + '" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer"' +
    ' onload="if (this.naturalWidth < ' + (minWidth || 300) + ') this.parentNode.remove()" onerror="this.parentNode.remove()"></div>';
}
function kicker(a) {
  const fresh = a.time && Date.now()/1000 - a.time < 3600;  // the red live dot marks stories from the last hour
  return '<div class="kicker">' + (fresh ? '<span class="dot" aria-hidden="true"></span>' : '') +
    '<b>' + esc(a.source) + '</b> · ' + esc(a.region) + ' · ' + ago(a.time) + '</div>';
}

document.getElementById("today").textContent =
  new Date().toLocaleDateString(undefined, { weekday:"long", year:"numeric", month:"long", day:"numeric" });

const chips = document.getElementById("chips");
chips.innerHTML = REGIONS.map(r =>
  '<button class="chip" type="button" data-r="' + r + '" aria-pressed="' + (r === region) + '">' + r + '</button>').join("");
chips.addEventListener("click", e => {
  const b = e.target.closest(".chip"); if (!b) return;
  region = b.dataset.r;
  chips.querySelectorAll(".chip").forEach(c => c.setAttribute("aria-pressed", String(c.dataset.r === region)));
  limit = PAGE_SIZE; draw();
  // Jump back to the top so the first stories of the chosen region are what you see.
  window.scrollTo(0, 0);
});
document.getElementById("q").addEventListener("input", e => {
  clearTimeout(timer); timer = setTimeout(() => { search = e.target.value; limit = PAGE_SIZE; draw(); }, 150);
});

// Show the stories in parts: the first PAGE_SIZE, then more each time "Show more stories" is pressed.
const PAGE_SIZE = 90;
let limit = PAGE_SIZE, rest = [];
const moreBtn = document.getElementById("more");
function card(a, i) {
  return '<article class="story fade" style="animation-delay:' + Math.min(i, 6) * 40 + 'ms"><a href="' + esc(a.link) + '" target="_blank" rel="noopener">' +
    pic(a) + kicker(a) + '<h3>' + esc(a.title) + '</h3><p>' + esc(a.summary) + '</p></a>' + alsoLine(a) + '</article>';
}
function showMoreButton() {
  const left = rest.length - limit;
  moreBtn.hidden = left <= 0;
  moreBtn.textContent = "Show more stories (" + left + " left)";
}
moreBtn.addEventListener("click", () => {
  const start = limit;
  limit += PAGE_SIZE;
  const list = document.getElementById("list");
  list.insertAdjacentHTML("beforeend", rest.slice(start, limit).map(card).join(""));
  // Keyboard users continue from the first new story.
  const first = list.children[start];
  if (first) first.querySelector("a").focus({ preventScroll: true });
  showMoreButton();
});

function draw() {
  const words = search.trim().toLowerCase();
  const shown = news.map(story => pick(story, words)).filter(Boolean);
  // The big top story needs a sharp picture, so skip sites known to send small ones.
  const leadIdx = shown.findIndex(a => a.image && !/mercopress|japantimes|guim/.test(a.image));
  const lead = leadIdx >= 0 ? shown[leadIdx] : null;
  rest = shown.filter((a, i) => i !== leadIdx);

  document.getElementById("lead").innerHTML = lead ?
    '<article class="lead fade"><a href="' + esc(lead.link) + '" target="_blank" rel="noopener">' + pic(lead, 600) + '</a>' +
    '<div>' + kicker(lead) + '<a href="' + esc(lead.link) + '" target="_blank" rel="noopener"><h2' + (lead.title.length > 90 ? ' class="long"' : '') + '>' + esc(lead.title) + '</h2></a>' +
    '<p>' + esc(lead.summary) + '</p>' + alsoLine(lead) + '</div></article>' : "";

  document.getElementById("list").innerHTML = rest.length ? rest.slice(0, limit).map(card).join("")
    : (lead ? "" : '<div class="empty">No stories match. Try another region, a different search word, or show more sources.</div>');

  const all = [...new Set(everything().map(a => a.source))], on = all.filter(s => !hidden.has(s)).length;
  document.getElementById("status").textContent =
    shown.length + " of " + news.length + " stories · " + (on < all.length ? on + " of " : "") + all.length + " sources · updated " +
    new Date().toLocaleTimeString([], { hour:"2-digit", minute:"2-digit" });
  showMoreButton();
}

async function load() {
  try {
    const res = await fetch("/api/news");
    news = await res.json();
    drawSources();
    draw();
  } catch (e) {
    document.getElementById("status").textContent = "Could not load the news. It will try again in a moment.";
    setTimeout(load, 15000);
  }
}
// The news comes inside the page, so draw it at once; after that, check for fresh news every 10 minutes.
if (Array.isArray(window.NEWS) && window.NEWS.length) { news = window.NEWS; drawSources(); draw(); openFromLink(); } else load().then(openFromLink);
setInterval(load, 10 * 60 * 1000);
</script>
</body></html>"""


# Small files: the tab icon, the share picture, and files that help search engines.
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


def static_file(name, content_type):
    with open(os.path.join(STATIC_DIR, name), "rb") as f:
        return f.read(), content_type


FILES = {
    "/favicon.svg": static_file("favicon.svg", "image/svg+xml"),
    "/favicon.ico": static_file("apple-touch-icon.png", "image/png"),  # older browsers ask for this name
    "/apple-touch-icon.png": static_file("apple-touch-icon.png", "image/png"),
    "/icon-512.png": static_file("icon-512.png", "image/png"),
    "/og.png": static_file("og.png", "image/png"),
    "/robots.txt": (f"User-agent: *\nAllow: /\nSitemap: {SITE}/sitemap.xml\n".encode(), "text/plain; charset=utf-8"),
    "/sitemap.xml": (f'''<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>{SITE}/</loc><changefreq>hourly</changefreq><priority>1.0</priority></url>
  <url><loc>{SITE}/about</loc><changefreq>monthly</changefreq><priority>0.5</priority></url>
</urlset>
'''.encode(), "application/xml"),
    "/site.webmanifest": (json.dumps({
        "name": "World News", "short_name": "World News", "start_url": "/", "display": "standalone",
        "background_color": "#faf8f3", "theme_color": "#faf8f3",
        "icons": [{"src": "/apple-touch-icon.png", "sizes": "180x180", "type": "image/png"},
                  {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"}],
    }).encode(), "application/manifest+json"),
}
NOT_FOUND = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Page not found · World News</title>
<body style="font:18px/1.5 Georgia,serif;max-width:560px;margin:15vh auto;padding:0 24px;background:#faf8f3;color:#111">
<h1 style="font-size:40px;margin:0 0 8px">Page not found</h1>
<p>This page doesn't exist. <a href="/" style="color:#111">Go to the latest headlines</a></p></body></html>""".encode()


# --- The About page: what the site is, how it works, and every newsroom ---
HOMEPAGES = {"BBC World": "https://www.bbc.com/news/world"}  # feed addresses that aren't the website


def homepage(name, feed_url):
    host = urllib.parse.urlparse(feed_url).netloc
    for prefix in ("feeds.", "rss."):
        if host.startswith(prefix):
            host = "www." + host[len(prefix):]
    return HOMEPAGES.get(name, "https://" + host)


def about_page():
    head = PAGE[:PAGE.index("</head>")]
    head = head.replace("<title>World News: headlines from every continent</title>", "<title>About · World News</title>")
    head = head.replace('<link rel="canonical" href="__SITE__/">', '<link rel="canonical" href="__SITE__/about">').replace("__SITE__", SITE)
    regions = {}
    for name, region, url in FEEDS:
        regions.setdefault(region, []).append(
            f'<li><a href="{html.escape(homepage(name, url))}" target="_blank" rel="noopener">{html.escape(name)}</a></li>')
    order = ["Global", "Europe", "North America", "South America", "Africa", "Middle East", "Asia", "Oceania"]
    lists = "".join(f"<div><h3>{r}</h3><ul>{''.join(regions[r])}</ul></div>" for r in order if r in regions)
    backups = ", ".join(sorted(BACKUP))
    return f"""{head}</head>
<body>
<header class="wrap about-top"><a class="name" href="/">World News</a><a href="/">Latest headlines</a></header>
<main class="wrap"><article class="about">
  <h1>About World News</h1>
  <p class="lede">World News puts the latest headlines from {len(FEEDS)} newsrooms on every continent on one page,
  so you can see what the world is reporting without visiting each site.</p>

  <h2>How it works</h2>
  <ul>
    <li>Every 10 minutes the site reads each newsroom's public news feed and collects its newest headlines.</li>
    <li>When several newsrooms report the same event, it is shown once, with links to the other versions under "Also covered by".</li>
    <li>Every headline links to the original article on the publisher's own site. The headlines, summaries and pictures belong to those publishers.</li>
    <li>A few newsrooms block automatic feed readers ({html.escape(backups)}), so their headlines come through Bing News and Google News instead.</li>
  </ul>

  <h2>Your choices and privacy</h2>
  <ul>
    <li>There are no accounts, no ads and no tracking.</li>
    <li>Light or dark mode and the newsrooms you hide are saved only in your own browser.</li>
    <li>Fonts load from Google Fonts, and pictures load straight from each publisher's site.</li>
  </ul>

  <h2>The newsrooms</h2>
  <div class="regions">{lists}</div>
</article></main>
<footer><div class="wrap foot">Headlines link to the original publishers. Updated every 10 minutes.<a href="/">Back to the headlines</a></div></footer>
</body></html>""".encode()


ABOUT = about_page()


def health():
    """For uptime monitors: 200 when the news is fresh and most feeds work, 503 when something is wrong."""
    get_news()
    failed = sorted(name for name, state in feed_status.items() if state.startswith("error"))
    age = (time.time() - cache["time"]) / 60
    problems = []
    if age > 30:
        problems.append(f"news is {age:.0f} minutes old")
    if len(failed) > 8:
        problems.append(f"{len(failed)} of {len(FEEDS)} feeds are failing")
    report = {
        "status": "problem" if problems else "ok",
        "problems": problems,
        "stories": len(cache["articles"]),
        "feeds_ok": len(FEEDS) - len(failed),
        "feeds_failing": failed,
        "news_age_minutes": round(age, 1),
    }
    return (503 if problems else 200), json.dumps(report, indent=1).encode()


class Handler(BaseHTTPRequestHandler):
    def do_HEAD(self):
        # Hosting sites and uptime monitors send HEAD requests to check the site is alive.
        if self.path.split("?")[0] == "/health":
            self.send_response(health()[0])
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()

    def do_GET(self):
        path = self.path.split("?")[0].split("#")[0]
        status, cache_for = 200, 60
        if path in FILES:
            body, content_type = FILES[path]
            cache_for = 86400  # icons and pictures rarely change: browsers may keep them for a day
        elif path == "/api/news":
            get_news()
            body = cache["json"]
            content_type = "application/json"
        elif path == "/health":
            status, body = health()
            content_type, cache_for = "application/json", 0
        elif path == "/api/status":  # which feeds loaded, and why the others failed
            get_news()
            body = json.dumps(dict(sorted(feed_status.items())), indent=1).encode()
            content_type = "application/json"
        elif path in ("/about", "/about/"):
            body, content_type, cache_for = ABOUT, "text/html; charset=utf-8", 3600
        elif path in ("/", "/index.html"):
            get_news()
            body = cache["page"]
            content_type = "text/html; charset=utf-8"
        else:
            status, body, content_type, cache_for = 404, NOT_FOUND, "text/html; charset=utf-8", 0
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", f"public, max-age={cache_for}" if cache_for else "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass  # keep the terminal quiet


if __name__ == "__main__":
    # Online hosts (like Render) tell us which port to use with PORT.
    # On your own PC it falls back to 8000.
    port = int(os.environ.get("PORT", 8000))
    threading.Thread(target=refresh_news, daemon=True).start()  # have news ready before the first visitor
    print(f"World News is running! Open http://localhost:{port}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
