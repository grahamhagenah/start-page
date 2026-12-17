"""Builds the page every new tab opens to: today's painting in a museum frame, with the clock and today's focus
on one side of it, with something to cook for each meal, and the weather, the next trains and a quote on the other.

Everything that can be fetched ahead is fetched here, at build time, for today and the next week, so the page
itself is plain static HTML that loads instantly and keeps working on days a scheduled build doesn't run. The
clock, the weather and the trains are the page's own, live in the browser.

    python3 build.py            # writes dist/index.html
    python3 build.py --sample   # the same page from built-in sample data, without the network

Standard library only.
"""

import hashlib
import json
import re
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


# --- Something to cook, from NYT Cooking ----------------------------------------------------------------
# A breakfast, a lunch and a dinner each day, from Cooking's own tag pages (its best-loved recipes first, then
# its newest). Its pages carry their recipes as data (Next.js's __NEXT_DATA__), so no key or login is needed to
# suggest them; opening one is on Cooking, with your own subscription.

COOKING = "https://cooking.nytimes.com"
MEALS = {"breakfast": "/tag/breakfast", "lunch": "/tag/lunch", "dinner": "/tag/weeknight"}
COOKING_PAGES = 2  # 48 recipes a page: the first, its best-loved; the second, its newest
# Something you'd make that day: a recipe that doesn't say how long, or takes longer than this (not counting a
# "plus overnight" or "plus marinating"), is left out
MEAL_MAX_MINUTES = {"breakfast": 45, "lunch": 60, "dinner": 75}
RECIPE_LOG = ROOT / "cache" / "recipes.json"  # Each day's picks once chosen, kept between builds like the quotes
RECIPE_MEMORY_DAYS = 45  # A recipe isn't suggested again within this many days


def cooking_minutes(text):
    """'1 hour 5 minutes', '1 1/2 hours', 'About 35 minutes, plus marinating' → minutes, or None."""
    text = (text or "").split(",")[0].lower()
    hours = re.search(r"(\d+)(?:\s+(\d)/(\d))?\s*hours?", text)
    mins = re.search(r"(\d+)\s*min", text)
    if not hours and not mins:
        return None
    total = 0
    if hours:
        total += int(hours.group(1)) * 60 + (int(hours.group(2)) * 60 // int(hours.group(3)) if hours.group(2) else 0)
    if mins:
        total += int(mins.group(1))
    return total


def parse_cooking(html):
    """The recipes on a Cooking page, in its order: title, link, how long, who, and its rating."""
    match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not match:
        raise ValueError("no __NEXT_DATA__ on the page")
    found, seen = [], set()

    def walk(node):
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        if not isinstance(node, dict):
            return
        url = node.get("url") or ""
        # Three shapes: a topic page's Recipe, a tag page's ScoopRecipe, and a tag's later pages' plain search result
        if (node.get("__typename") in ("Recipe", "ScoopRecipe") or node.get("type") == "recipe") and "/recipes/" in url:
            url = "https:" + url if url.startswith("//") else COOKING + url if url.startswith("/") else url
            title = node.get("title") or (node.get("headline") or {}).get("default")
            if title and url not in seen:
                seen.add(url)
                legacy = ((node.get("legacyTime") or {}).get("totalTime") or {})
                plain_time = node.get("time") if isinstance(node.get("time"), str) else ""
                time_text = legacy.get("display") or node.get("totalTimeDisplay") or plain_time or ""
                minutes = legacy.get("minutes") if isinstance(legacy.get("minutes"), int) else cooking_minutes(time_text)
                by = node.get("consolidatedBylineString") or (node.get("contentAttribution") or {}).get("cardByline") or ", ".join(
                    b.get("displayName", "") for b in node.get("cardBylines") or [] if isinstance(b, dict))
                rating = node.get("rating") or {}
                if not rating and isinstance(node.get("ratings"), dict):
                    rating = {"roundedAverage": node["ratings"].get("avgRating"), "count": node["ratings"].get("numRatings")}
                found.append({"title": " ".join(title.split()), "url": url.split("?")[0], "time": time_text.strip(),
                              "minutes": minutes, "by": by.strip(), "stars": rating.get("roundedAverage"),
                              "ratings": rating.get("count")})
            return
        for value in node.values():
            walk(value)

    walk(json.loads(match.group(1)))
    return found


def cooking():
    """Each meal's candidates, from the first few pages of its tag. A meal that can't be read is left out."""
    meals = {}
    for meal, path in MEALS.items():
        found = []
        for page in range(1, COOKING_PAGES + 1):
            try:
                found += parse_cooking(fetch(f"{COOKING}{path}" + (f"?page={page}" if page > 1 else "")))
            except Exception as error:
                note_error(f"cooking {meal} page {page}", error)
                break
        quick = [r for r in found if r["minutes"] is not None and r["minutes"] <= MEAL_MAX_MINUTES[meal]]
        if quick:
            meals[meal] = quick
    return meals


def recipes_by_day(days, found, log_path=RECIPE_LOG):
    """A breakfast, lunch and dinner for each of `days`. A day that already has its picks keeps them, so they
    don't change when the page is rebuilt; a new day gets ones not suggested lately, never the same recipe
    twice in a day. A meal with nothing found keeps whatever it had."""
    try:
        log = json.loads(log_path.read_text())
    except Exception:
        log = {}
    first = min(days) if days else ""
    oldest = (datetime.fromisoformat(first) - timedelta(days=RECIPE_MEMORY_DAYS)).date().isoformat() if first else ""
    log = {day: picks for day, picks in log.items() if day >= oldest and isinstance(picks, dict)}
    used = {r["url"] for picks in log.values() for r in picks.values()}
    for day in sorted(days):
        picks = log.setdefault(day, {})
        for meal, candidates in found.items():
            if meal in picks:
                continue
            today = {r["url"] for r in picks.values()}
            fresh = [r for r in candidates if r["url"] not in used and r["url"] not in today]
            pool = fresh or [r for r in candidates if r["url"] not in today] or candidates
            # Among the best-loved few not used lately, one by the date, so it isn't always the very top one
            seed = int(hashlib.sha1(f"{day}{meal}".encode()).hexdigest(), 16)
            pick = pool[seed % min(len(pool), 12)]
            picks[meal] = pick
            used.add(pick["url"])
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(json.dumps(log, ensure_ascii=False, indent=1, sort_keys=True))
    except Exception as error:
        note_error("recipe log", error)
    return {day: log[day] for day in days if log.get(day)}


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


# The step through the pool from one day to the next. (Chosen to differ from the old reddit.grahamhagenah.com
# page's, which is retired; kept so the paintings already shown don't change.)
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
    data = {**data, "frames": frames()}
    page = (ROOT / "template.html").read_text().replace("/*DATA*/null", script_json(data))
    (OUT / "index.html").write_text(page)
    (OUT / "CNAME").write_text(DOMAIN + "\n")
    # The moon the page lights for each night's phase (made by tools/make-moon.py)
    (OUT / "moon").mkdir(parents=True, exist_ok=True)
    (OUT / "moon" / "moon.png").write_bytes((ROOT / "moon" / "moon.png").read_bytes())
    (OUT / "status.json").write_text(json.dumps(
        {"built": data["built"],
         "art": {k: f"{v['title']} — {v['author']}" for k, v in data.get("art", {}).items()},
         "meals": {k: {meal: r["title"] for meal, r in v.items()} for k, v in data.get("meals", {}).items()},
         "errors": ERRORS},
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
    write_page({"quotes": quotes_by_day(dates, quotes()), "art": art, "meals": recipes_by_day(dates, cooking()),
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
    sample_quotes = {d.isoformat(): FALLBACK_QUOTES[d.toordinal() % len(FALLBACK_QUOTES)] for d in dates}
    sample_meals = {"breakfast": {"title": "Perfect Buttermilk Pancakes", "url": f"{COOKING}/recipes/1016792-perfect-buttermilk-pancakes",
                                  "time": "10 minutes", "minutes": 10, "by": "Sam Sifton", "stars": 5, "ratings": 17463},
                    "lunch": {"title": "Red Lentil Soup", "url": f"{COOKING}/recipes/1016062-red-lentil-soup",
                              "time": "45 minutes", "minutes": 45, "by": "Melissa Clark", "stars": 5, "ratings": 44177},
                    "dinner": {"title": "Turmeric-Black Pepper Chicken With Asparagus", "url": f"{COOKING}/recipes/1021204-turmeric-black-pepper-chicken-with-asparagus",
                               "time": "15 minutes", "minutes": 15, "by": "Ali Slagle", "stars": 5, "ratings": 28510}}
    write_page({"quotes": sample_quotes, "art": {d.isoformat(): work for d in dates},
                "meals": {d.isoformat(): sample_meals for d in dates}, "built": "sample"})


if __name__ == "__main__":
    build_sample() if "--sample" in sys.argv else build()
