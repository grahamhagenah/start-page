"""Builds the page every new tab opens to: today's painting in a museum frame, and beside it a clock, the
weather, my links, a quote and the news.

Everything that can be fetched ahead is fetched here, at build time, for today and the next week, so the page
itself is plain static HTML that loads instantly and keeps working on days a scheduled build doesn't run. The
clock and the weather are the page's own, live in the browser.

    python3 build.py            # writes dist/index.html
    python3 build.py --sample   # the same page from built-in sample data, without the network

Standard library only.
"""

import hashlib
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).parent
OUT = ROOT / "dist"
DOMAIN = "start.grahamhagenah.com"
TZ = ZoneInfo("America/New_York")
BUILD_SECONDS = 240  # Stop fetching more days after this, so one slow source can't stall a build.
DAYS_AHEAD = 7  # Days built in advance, so a missed scheduled build doesn't leave the page stale.
USER_AGENT = f"start-page/1.0 (https://{DOMAIN}; a personal start page)"
LINKS = ROOT / "links.json"  # The links in the column, in order: edit this file to change them.

FALLBACK_QUOTES = [
    ["Clarity comes from subtraction.", "Greg McKeown"],
    ["Less, but better.", "Dieter Rams"],
    ["It is not daily increase but daily decrease; hack away the unessential.", "Bruce Lee"],
    ["A man is rich in proportion to the number of things he can afford to let alone.", "Henry David Thoreau"],
    ["You have power over your mind, not outside events. Realize this, and you will find strength.",
     "Marcus Aurelius"],
    ["Perfection is achieved not when there is nothing more to add, but when there is nothing left to take "
     "away.", "Antoine de Saint-Exupéry"],
]


ERRORS = []  # What went wrong this build, published as status.json for a look without the Actions logs.


def note_error(where, error):
    message = f"{where}: {type(error).__name__}: {error}"
    print(message, file=sys.stderr)
    ERRORS.append(message)


_host_failures = {}  # A host that has failed twice in this build isn't asked again, so a slow one can't stall it.


def read_within(response, seconds):
    """Read a response, giving up if the whole download takes longer than `seconds`."""
    started, chunks = time.monotonic(), []
    while True:
        chunk = response.read(65536)
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)
        if time.monotonic() - started > seconds:
            raise TimeoutError(f"download took over {seconds}s")


def fetch(url, timeout=20, total=60):
    host = urllib.parse.urlsplit(url).netloc
    if _host_failures.get(host, 0) >= 2:
        raise RuntimeError(f"skipping {host}: failed twice already this build")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "AIC-User-Agent": USER_AGENT,
                                                   "Accept": "*/*"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return read_within(response, total).decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        if error.code != 404:
            _host_failures[host] = _host_failures.get(host, 0) + 1
        raise
    except Exception:
        _host_failures[host] = _host_failures.get(host, 0) + 1
        raise


def fetch_bytes(url, timeout=30):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "AIC-User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def localize_images(items):
    """Copy each item's picture into the site, so it loads from our own address. Some museums' servers turn
    away browsers they don't recognize; this way only the build has to get through. On failure the item
    keeps the original address."""
    folder = OUT / "img"
    folder.mkdir(parents=True, exist_ok=True)
    for item in items:
        for key in ("image", "large"):
            url = item.get(key) or ""
            if not url.startswith("http"):
                continue
            name = hashlib.sha1(url.encode()).hexdigest()[:16] + ".jpg"
            try:
                if not (folder / name).exists():
                    (folder / name).write_bytes(fetch_bytes(url, timeout=60))
                item[key] = f"img/{name}"
            except Exception as error:
                note_error(f"image {url}", error)


def fetch_json(url, timeout=30):
    return json.loads(fetch(url, timeout))


# --- Quotes ---------------------------------------------------------------------------------------------

def parse_quotes(data):
    """ZenQuotes' batch, minus the fake quote it sends back when rate-limited."""
    return [[d["q"].strip(), d["a"].strip()] for d in data
            if isinstance(d, dict) and d.get("q") and d.get("a") and d["a"] != "zenquotes.io"]


def quotes():
    try:
        found = parse_quotes(fetch_json("https://zenquotes.io/api/quotes"))
        if found:
            return found
    except Exception as error:
        note_error("quotes", error)
    return FALLBACK_QUOTES


QUOTE_LOG = ROOT / "cache" / "quotes.json"  # Each day's quote once chosen, kept between builds by GitHub's cache.
QUOTE_MEMORY_DAYS = 120  # A quote isn't used again within this many days.


def quotes_by_day(days, found, log_path=QUOTE_LOG):
    """One quote for each of `days` (ISO dates). A day that already has one keeps it, so the quote doesn't change
    when the page is rebuilt later that day; a new day gets the first of `found` not used recently."""
    try:
        log = json.loads(log_path.read_text())
    except Exception:
        log = {}
    first = min(days) if days else ""
    oldest = (datetime.fromisoformat(first) - timedelta(days=QUOTE_MEMORY_DAYS)).date().isoformat() if first else ""
    log = {day: quote for day, quote in log.items() if day >= oldest}
    used = {quote[0] for quote in log.values()}
    fresh = [quote for quote in found if quote[0] not in used]
    for day in sorted(days):
        if day not in log:
            # Out of new ones (a small batch, or the fallbacks): reuse, by date, rather than leave a day bare.
            log[day] = fresh.pop(0) if fresh else found[datetime.fromisoformat(day).toordinal() % len(found)]
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(json.dumps(log, ensure_ascii=False, indent=1, sort_keys=True))
    except Exception as error:
        note_error("quote log", error)
    return {day: log[day] for day in days}


# --- Painting from the Art Institute of Chicago --------------------------------------------------------

AIC = "https://api.artic.edu/api/v1/artworks/search"
AIC_FIELDS = ["id", "title", "artist_display", "date_display", "image_id"]
_paintings = []


def aic_search(query):
    params = json.dumps({"fields": AIC_FIELDS + ["artwork_type_title"], "limit": 100, **query}, separators=(",", ":"))
    return fetch_json(f"{AIC}?params={urllib.parse.quote(params)}").get("data") or []


def parse_painting(art):
    if not art.get("image_id"):
        return None
    artist = (art.get("artist_display") or "Unknown artist").split("\n")[0].strip()
    return {"kind": "painting", "title": art.get("title", ""), "author": artist,
            "date": art.get("date_display", ""),
            "type": art.get("artwork_type_title", ""),
            "image": f"https://www.artic.edu/iiif/2/{art['image_id']}/full/843,/0/default.jpg",
            # Twice the size, for looking closely. The museum's server turns browsers away, so this is copied
            # into the site like the smaller one.
            "large": f"https://www.artic.edu/iiif/2/{art['image_id']}/full/1686,/0/default.jpg",
            "link": f"https://www.artic.edu/artworks/{art['id']}", "source": "the Art Institute of Chicago"}


# The reddit page (reddit.grahamhagenah.com) uses the same pool with this multiplier. A different one here, so
# the two pages don't show the same painting on the same day.
PAINTING_STEP = 53


def painting(seed):
    """A painting or photograph from the museum's essentials: the works it counts among its best and most
    important, in the public domain."""
    if not _paintings:
        essentials = [{"term": {"is_public_domain": True}}, {"term": {"is_boosted": True}}]
        kinds = {"bool": {"should": [{"match": {"artwork_type_title": "Painting"}},
                                     {"match": {"artwork_type_title": "Photograph"}}],
                          "minimum_should_match": 1}}
        found = []
        for page in (1, 2, 3):
            try:
                found += aic_search({"query": {"bool": {"must": essentials + [kinds]}}, "page": page})
            except Exception as error:
                note_error(f"art page {page}", error)
                break
        if len(found) < 20:  # Fall back to the essential paintings alone, which is known to work.
            found += aic_search({"query": {"bool": {"must": essentials + [{"term": {"artwork_type_id": 1}}]}}})
        seen = set()
        for art in found:
            item = parse_painting(art)
            if item and item["link"] not in seen:
                seen.add(item["link"])
                _paintings.append(item)
        _paintings.sort(key=lambda p: p["link"])  # A stable order, so a day's pick doesn't change between builds.
    return _paintings[(seed * PAINTING_STEP) % len(_paintings)] if _paintings else None


# --- The news page's latest posts ---------------------------------------------------------------------

NEWS_FEED = "https://news.grahamhagenah.com/feed.xml"
NEWS_COUNT = 3


def parse_news(xml_text, count=NEWS_COUNT):
    """The newest post from each of `count` different sites in the news page's RSS feed (newest first):
    title, link and the site's name, so one busy site doesn't fill the list."""
    import xml.etree.ElementTree as ET
    creator = "{http://purl.org/dc/elements/1.1/}creator"
    posts = []
    for item in ET.fromstring(xml_text).iter("item"):
        title, link = (item.findtext("title") or "").strip(), (item.findtext("link") or "").strip()
        source = (item.findtext(creator) or "").strip()
        if title and link.startswith("http") and source not in {post["source"] for post in posts}:
            posts.append({"title": title, "link": link, "source": source})
        if len(posts) == count:
            break
    return posts


def news():
    """Baked in so the card has headlines at once; the page fetches the feed again on each visit for newer ones."""
    try:
        return parse_news(fetch(NEWS_FEED))
    except Exception as error:
        note_error("news", error)
        return []


# --- Links ----------------------------------------------------------------------------------------------

def parse_links(data):
    """The links from links.json: each a name and an http(s) address. Anything else is left out and noted, so
    a typo in the file drops one link rather than the page."""
    links = []
    for entry in data if isinstance(data, list) else []:
        name = str(entry.get("name", "")).strip() if isinstance(entry, dict) else ""
        url = str(entry.get("url", "")).strip() if isinstance(entry, dict) else ""
        if name and urllib.parse.urlsplit(url).scheme in ("http", "https"):
            links.append({"name": name, "url": url})
        else:
            ERRORS.append(f"links.json: skipped {entry!r}")
    return links


def links():
    try:
        return parse_links(json.loads(LINKS.read_text()))
    except Exception as error:
        note_error("links", error)
        return []


# --- Putting it together --------------------------------------------------------------------------------

def script_json(data):
    """JSON that's safe inside a <script> element."""
    return (json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def frames():
    """The museum frames the painting can hang in (made by tools/cut-frames.py), copied into the site."""
    folder = ROOT / "frames"
    try:
        found = json.loads((folder / "frames.json").read_text())
    except Exception as error:
        note_error("frames", error)
        return []
    (OUT / "frames").mkdir(parents=True, exist_ok=True)
    for frame in found:
        (OUT / "frames" / frame["file"]).write_bytes((folder / frame["file"]).read_bytes())
    return found


def write_page(data):
    OUT.mkdir(exist_ok=True)
    data = {**data, "frames": frames(), "links": links()}
    page = (ROOT / "template.html").read_text().replace("/*DATA*/null", script_json(data))
    (OUT / "index.html").write_text(page)
    (OUT / "CNAME").write_text(DOMAIN + "\n")
    (OUT / "status.json").write_text(json.dumps(
        {"built": data["built"],
         "art": {k: f"{v['title']} — {v['author']}" for k, v in data.get("art", {}).items()}, "errors": ERRORS},
        indent=1))
    print(f"wrote {OUT / 'index.html'}: {len(data['quotes'])} quotes, art for {sorted(data['art'])}")


def build():
    today = datetime.now(TZ).date()
    art = {}
    started = time.monotonic()
    # From yesterday, for anywhere it's still yesterday, through the next week.
    for offset in range(-1, DAYS_AHEAD):
        if time.monotonic() - started > BUILD_SECONDS:
            ERRORS.append(f"stopped after {BUILD_SECONDS}s with {len(art)} days made")
            break
        day = today + timedelta(days=offset)
        try:
            work = painting(day.toordinal())
            if work:
                art[day.isoformat()] = work
        except Exception as error:
            note_error(f"{day} art", error)
    OUT.mkdir(exist_ok=True)
    localize_images(list(art.values()))
    dates = [(today + timedelta(days=offset)).isoformat() for offset in range(-1, DAYS_AHEAD)]
    write_page({"quotes": quotes_by_day(dates, quotes()), "art": art, "news": news(),
                "built": datetime.now(TZ).isoformat(timespec="minutes")})


def build_sample():
    """The page with made-up data, to look at a change without the network. The painting is a sample too: a
    plain placeholder unless dist/img already holds one from a real build."""
    today = datetime.now(TZ).date()
    dates = [(today + timedelta(days=n)) for n in range(-1, 7)]
    image = next(iter(sorted((OUT / "img").glob("*.jpg"))), None) if (OUT / "img").exists() else None
    work = {"kind": "painting", "title": "A Sunday on La Grande Jatte — 1884", "author": "Georges Seurat",
            "date": "1884–86", "type": "Painting", "image": f"img/{image.name}" if image else "",
            "link": "https://www.artic.edu/artworks/27992", "source": "the Art Institute of Chicago"}
    sample_news = [{"title": "A sample headline from the news page", "link": "https://news.grahamhagenah.com",
                    "source": "NYTimes"},
                   {"title": "Another post, long enough that its title runs onto a second line in the card",
                    "link": "https://news.grahamhagenah.com", "source": "The Verge"},
                   {"title": "A third", "link": "https://news.grahamhagenah.com", "source": "LessWrong"}]
    sample_quotes = {d.isoformat(): FALLBACK_QUOTES[d.toordinal() % len(FALLBACK_QUOTES)] for d in dates}
    write_page({"quotes": sample_quotes, "art": {d.isoformat(): work for d in dates},
                "news": sample_news, "built": "sample"})


if __name__ == "__main__":
    build_sample() if "--sample" in sys.argv else build()
