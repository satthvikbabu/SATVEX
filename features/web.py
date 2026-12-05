"""Internet features: web lookups, reading pages, YouTube transcripts, weather and Stack Overflow answers.

Everything here is used only when the user asks for it (and can be switched off in Settings).
Only free services that allow apps and need no account are used, and SATVEX identifies itself honestly:
  Wikipedia API + DuckDuckGo Instant Answers + Google News RSS (lookups), Open-Meteo (weather),
  Stack Exchange API (errors), YouTube captions.
Web text is treated as DATA for the model: SATVEX never performs actions because a page said so.
"""
import html
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.parse import quote_plus, urlparse

from features.settings import get_setting

log = logging.getLogger("satvex.web")
# Honest identification with a contact link (required by Wikipedia's API policy).
USER_AGENT = "SATVEX/6.1 (+https://github.com/satthvikbabu/SATVEX) python-httpx"
MAX_BYTES = 3_000_000
URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.I)
YOUTUBE_RE = re.compile(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|embed/|live/)|youtu\.be/)([A-Za-z0-9_-]{11})")


class WebError(Exception):
    """User-facing problem (message is safe to show)."""


def internet_allowed():
    return get_setting("internet") != "0"


def _check_allowed():
    if not internet_allowed():
        raise WebError("Internet features are turned off. Turn them on in **Settings & Backup → Internet**.")


def _client(timeout=15):
    import httpx
    return httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": USER_AGENT,
                                                                         "Accept-Language": "en-US,en;q=0.8"})


# --------------------------------------------------------------------------- HTML -> text
class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form", "aside", "button", "iframe"}
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article", "pre",
             "blockquote", "table", "ul", "ol"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.title, self._skip, self._in_title = [], "", 0, False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in self.BLOCK:
            self.parts.append("\n")
        if tag in ("h1", "h2", "h3"):
            self.parts.append("## ")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.parts.append(data)


def html_to_text(markup, min_line=40):
    """(title, readable text) from an HTML page. Lines shorter than min_line (menus, buttons) are dropped."""
    p = _TextExtractor()
    try:
        p.feed(markup or "")
        p.close()
    except Exception:
        pass
    text = "".join(p.parts)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    lines = [ln.strip() for ln in text.split("\n")]
    # drop very short lines (menus, buttons) but keep headings
    lines = [ln for ln in lines if len(ln) > min_line or ln.startswith("## ")]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return " ".join(p.title.split()), text


# --------------------------------------------------------------------------- search
NEWSY = re.compile(r"\b(news|latest|today|yesterday|this week|recent|recently|current|currently|now|price|score|"
                   r"result|results|update|updates|announced|launch|election|match|20\d\d)\b", re.I)


def _clean(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", s or "")).split())


def parse_news_rss(xml, k=6):
    """Items from a Google News RSS feed: [{title, url, snippet}]."""
    out = []
    for item in re.findall(r"<item>(.*?)</item>", xml or "", re.S)[:k]:
        get = lambda tag: (re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", item, re.S) or [None, ""])[1]
        title = _clean(get("title").replace("<![CDATA[", "").replace("]]>", ""))
        out.append({"title": title, "url": _clean(get("link")),
                    "snippet": f"News, {_clean(get('source'))}, published {_clean(get('pubDate'))}: {title}"})
    return out


def wikipedia(query, k=3):
    """Top Wikipedia articles with their plain text: [{title, url, snippet, text}]."""
    api = "https://en.wikipedia.org/w/api.php"
    with _client() as c:
        hits = c.get(api, params={"action": "query", "list": "search", "srsearch": query, "srlimit": k,
                                  "format": "json", "formatversion": 2}).json().get("query", {}).get("search", [])

        def article(h):
            pages = c.get(api, params={"action": "query", "prop": "extracts", "explaintext": 1, "titles": h["title"],
                                       "format": "json", "formatversion": 2}).json()["query"]["pages"]
            return {"title": f"{h['title']} - Wikipedia", "snippet": _clean(h.get("snippet")),
                    "url": "https://en.wikipedia.org/wiki/" + quote_plus(h["title"].replace(" ", "_"), safe="_()"),
                    "text": pages[0].get("extract", "")}
        with ThreadPoolExecutor(max_workers=k) as pool:
            return list(pool.map(article, hits))


def instant_answer(query):
    """DuckDuckGo's official Instant Answer API (short facts, definitions, calculations)."""
    with _client(10) as c:
        d = c.get("https://api.duckduckgo.com/", params={"q": query, "format": "json", "no_html": 1,
                                                         "skip_disambig": 1}).json()
    text = d.get("Answer") or d.get("AbstractText") or d.get("Definition") or ""
    if not text:
        return None
    return {"title": f"{d.get('Heading') or query} - {d.get('AbstractSource') or 'DuckDuckGo'}",
            "url": d.get("AbstractURL") or d.get("DefinitionURL") or search_url(query), "snippet": text, "text": text}


def news(query, k=6):
    with _client() as c:
        r = c.get("https://news.google.com/rss/search", params={"q": query, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
        r.raise_for_status()
    return parse_news_rss(r.text, k)


def search(query, want_news=None):
    """Look something up on the permitted sources. Returns [{title, url, snippet, text}]."""
    _check_allowed()
    query = " ".join((query or "").split())
    if not query:
        raise WebError("What should I look up?")
    want_news = NEWSY.search(query) is not None if want_news is None else want_news
    jobs = {"wiki": lambda: wikipedia(query), "ia": lambda: instant_answer(query)}
    if want_news:
        jobs["news"] = lambda: news(query)
    found, errors = {}, []
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {name: pool.submit(fn) for name, fn in jobs.items()}
        for name, fut in futures.items():
            try:
                found[name] = fut.result()
            except Exception as exc:
                log.info("Lookup source %s failed: %s", name, exc)
                errors.append(name)
    results = []
    if found.get("ia"):
        results.append(found["ia"])
    if want_news:
        results += [{**n, "text": n["snippet"]} for n in found.get("news", [])]
    results += [w for w in found.get("wiki", []) if w.get("text")]
    if not results:
        if len(errors) == len(jobs):
            raise WebError("I couldn't reach the internet sources - check your connection and try again.")
        raise WebError("I couldn't find anything online about that. Try different words.")
    return results


# --------------------------------------------------------------------------- pages
def fetch_page(url, max_chars=40000):
    """{"title", "url", "text"} for a web page or online PDF."""
    _check_allowed()
    if urlparse(url).scheme not in ("http", "https"):
        raise WebError("Only http:// and https:// links can be opened.")
    try:
        with _client(20) as c, c.stream("GET", url) as r:
            r.raise_for_status()
            kind = r.headers.get("content-type", "").lower()
            data = b""
            for chunk in r.iter_bytes():
                data += chunk
                if len(data) > MAX_BYTES:
                    break
            final = str(r.url)
    except Exception as exc:
        raise WebError(f"Couldn't open {url} ({type(exc).__name__}). The site may be down or block automated readers.") from None
    if "pdf" in kind or final.lower().endswith(".pdf"):
        import io
        import pypdf
        reader = pypdf.PdfReader(io.BytesIO(data))
        text = "\n".join((p.extract_text() or "") for p in reader.pages[:40])
        title = urlparse(final).path.rsplit("/", 1)[-1]
    elif "html" in kind or not kind or "xml" in kind:
        title, text = html_to_text(data.decode(r.encoding or "utf-8", errors="replace"))
    elif kind.startswith("text/"):
        title, text = urlparse(final).path.rsplit("/", 1)[-1], data.decode("utf-8", errors="replace")
    else:
        raise WebError(f"That link is a file of type {kind.split(';')[0]}, not a page SATVEX can read.")
    if len(text.strip()) < 200:
        raise WebError("That page has almost no readable text (it may need JavaScript or a login).")
    return {"title": title or final, "url": final, "text": text[:max_chars]}


def best_excerpt(text, query, size=1800):
    """The part of a long page that best matches the question."""
    if len(text) <= size:
        return text
    words = {w for w in re.findall(r"[a-z0-9]{3,}", query.lower())}
    paras = [p for p in re.split(r"\n\s*\n|\n(?=## )", text) if p.strip()]
    scored = sorted(range(len(paras)), key=lambda i: -sum(paras[i].lower().count(w) for w in words))
    keep, total = set(), 0
    for i in scored:
        if total >= size:
            break
        keep.add(i)
        total += len(paras[i])
    out = "\n".join(paras[i] for i in sorted(keep))
    return out[:size]


def research(query, progress=None, max_sources=7):
    """Look the question up and return sources trimmed to the passages that matter, for the model."""
    say = progress or (lambda _m: None)
    say("Looking it up online (Wikipedia, news, instant answers)...")
    sources = []
    for res in search(query)[:max_sources]:
        text = best_excerpt(res.get("text") or res.get("snippet", ""), query, size=1800)
        if text.strip():
            sources.append({**res, "text": text})
    return sources


def format_sources(sources):
    return "\n\n".join(f"[{i}] {s['title']} ({s['url']})\n{s['text']}" for i, s in enumerate(sources, 1))


def source_list(sources):
    return "\n".join(f"{i}. {s['title']} - {s['url']}" for i, s in enumerate(sources, 1))


# --------------------------------------------------------------------------- YouTube
def youtube_id(url):
    m = YOUTUBE_RE.search(url or "")
    return m.group(1) if m else None


def youtube_transcript(url):
    """{"title", "url", "text"} with [mm:ss] timestamps every ~30 seconds."""
    _check_allowed()
    vid = youtube_id(url)
    if not vid:
        raise WebError("That doesn't look like a YouTube video link.")
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError:
        raise WebError("YouTube support needs the 'youtube-transcript-api' package.") from None
    api = YouTubeTranscriptApi()
    try:
        try:
            snippets = list(api.fetch(vid, languages=["en", "en-US", "en-GB", "hi", "te", "ta"]))
        except Exception:
            listing = api.list(vid)  # any language, translated to English if possible
            tr = next(iter(listing))
            try:
                tr = tr.translate("en")
            except Exception:
                pass
            snippets = list(tr.fetch())
    except Exception as exc:
        raise WebError("This video has no captions SATVEX can read (or YouTube blocked the request). "
                       f"({type(exc).__name__})") from None
    lines, block, block_start = [], [], 0.0
    for s in snippets:
        start = float(getattr(s, "start", 0) or 0)
        text = " ".join(str(getattr(s, "text", "")).split())
        if not block:
            block_start = start
        block.append(text)
        if start - block_start >= 30:
            lines.append(f"[{int(block_start // 60):02d}:{int(block_start % 60):02d}] " + " ".join(block))
            block = []
    if block:
        lines.append(f"[{int(block_start // 60):02d}:{int(block_start % 60):02d}] " + " ".join(block))
    title = f"YouTube video {vid}"
    try:
        with _client(10) as c:
            meta = c.get("https://www.youtube.com/oembed", params={"url": f"https://www.youtube.com/watch?v={vid}",
                                                                    "format": "json"}).json()
            title = meta.get("title") or title
    except Exception:
        pass
    return {"title": title, "url": f"https://www.youtube.com/watch?v={vid}", "text": "\n".join(lines)}


# --------------------------------------------------------------------------- weather (Open-Meteo)
WMO = {0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "fog",
       51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
       66: "freezing rain", 67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
       80: "rain showers", 81: "rain showers", 82: "violent rain showers", 85: "snow showers", 86: "snow showers",
       95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail"}


def weather(city=None):
    """Today's weather for a city name: dict with text summary."""
    _check_allowed()
    city = (city or get_setting("weather_city") or "").strip()
    if not city:
        raise WebError("Which city? Set your city in **Settings & Backup → Internet**, or ask *weather in Hyderabad*.")
    try:
        with _client(10) as c:
            geo = c.get("https://geocoding-api.open-meteo.com/v1/search",
                        params={"name": city, "count": 1, "language": "en"}).json().get("results") or []
            if not geo:
                raise WebError(f"I couldn't find a place called **{city}**.")
            g = geo[0]
            data = c.get("https://api.open-meteo.com/v1/forecast", params={
                "latitude": g["latitude"], "longitude": g["longitude"], "timezone": "auto", "forecast_days": 1,
                "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code,uv_index_max"}).json()
    except WebError:
        raise
    except Exception as exc:
        raise WebError(f"The weather service couldn't be reached ({type(exc).__name__}).") from None
    cur, day = data.get("current", {}), data.get("daily", {})
    first = lambda key: (day.get(key) or [None])[0]
    place = ", ".join(x for x in (g.get("name"), g.get("admin1"), g.get("country")) if x)
    rain = first("precipitation_probability_max")
    return {"place": place, "now": cur.get("temperature_2m"), "feels": cur.get("apparent_temperature"),
            "sky": WMO.get(cur.get("weather_code"), "unknown"), "high": first("temperature_2m_max"),
            "low": first("temperature_2m_min"), "rain": rain, "uv": first("uv_index_max"),
            "humidity": cur.get("relative_humidity_2m"), "wind": cur.get("wind_speed_10m"),
            "day_sky": WMO.get(first("weather_code"), "unknown")}


def weather_text(w):
    rain = w["rain"]
    tip = (" ☔ Take an umbrella." if rain is not None and rain >= 50 else "") + \
          (" 🧴 High UV - use sunscreen." if (w.get("uv") or 0) >= 7 else "")
    return (f"**{w['place']}**: {w['now']}°C now ({w['sky']}, feels like {w['feels']}°C). "
            f"Today {w['low']}-{w['high']}°C, {w['day_sky']}, {rain if rain is not None else '?'}% chance of rain, "
            f"humidity {w['humidity']}%, wind {w['wind']} km/h.{tip}")


# --------------------------------------------------------------------------- errors (Stack Overflow)
def error_query(error_text):
    """The most searchable line of an error message / traceback."""
    lines = [ln.strip() for ln in (error_text or "").strip().splitlines() if ln.strip()]
    if not lines:
        return ""
    candidates = [ln for ln in lines if re.match(r"^[\w.]*(?:Error|Exception|Warning)\b.*:", ln)] or \
                 [ln for ln in lines if re.search(r"(?:error|exception|failed|cannot|can't|undefined|not found)", ln, re.I)]
    line = (candidates or lines)[-1]
    # Remove long or multi-word quoted values (too specific); keep short names like 'numpy' or 'str'.
    # The look-behind leaves apostrophes inside words like "can't" alone.
    line = re.sub(r"(?<![A-Za-z])(['\"])([^'\"\n]{0,80})\1",
                  lambda m: m.group(0) if re.fullmatch(r"[\w.]{1,30}", m.group(2)) else "", line)
    line = re.sub(r"(?:[A-Za-z]:)?[\\/][^\s:]+", "", line)   # remove file paths
    line = re.sub(r"\b0x[0-9a-f]+\b|\b\d+\b", "", line, flags=re.I)
    return " ".join(line.split())[:150]


def stackoverflow(error_text, k=3):
    """Top Stack Overflow Q&As for an error: [{title, url, text}]."""
    _check_allowed()
    q = error_query(error_text)
    if not q:
        raise WebError("Paste the error message after /error.")
    api = "https://api.stackexchange.com/2.3"
    try:
        with _client(15) as c:
            qs = c.get(f"{api}/search/advanced", params={"order": "desc", "sort": "relevance", "q": q,
                                                         "site": "stackoverflow", "answers": 1, "pagesize": k}).json()
            items = qs.get("items", [])
            if not items:  # looser search
                qs = c.get(f"{api}/search/excerpts", params={"order": "desc", "sort": "relevance", "q": q,
                                                             "site": "stackoverflow", "pagesize": k}).json()
                items = [i for i in qs.get("items", []) if i.get("item_type") == "question"]
            if not items:
                return []
            ids = ";".join(str(i["question_id"]) for i in items[:k])
            ans = c.get(f"{api}/questions/{ids}/answers", params={"order": "desc", "sort": "votes",
                                                                  "site": "stackoverflow", "filter": "withbody",
                                                                  "pagesize": 30}).json().get("items", [])
    except Exception as exc:
        raise WebError(f"Stack Overflow couldn't be reached ({type(exc).__name__}).") from None
    out = []
    for it in items[:k]:
        answers = sorted((a for a in ans if a.get("question_id") == it["question_id"]),
                         key=lambda a: (not a.get("is_accepted"), -a.get("score", 0)))
        if not answers:
            continue
        _t, body = html_to_text("<div>" + answers[0].get("body", "") + "</div>", min_line=0)
        body = body or re.sub(r"<[^>]+>", " ", html.unescape(answers[0].get("body", "")))
        out.append({"title": html.unescape(it.get("title", "Stack Overflow question")),
                    "url": it.get("link") or f"https://stackoverflow.com/q/{it['question_id']}",
                    "text": ("(accepted answer) " if answers[0].get("is_accepted") else "") + body[:1800]})
    return out


def search_url(query):
    return "https://duckduckgo.com/?q=" + quote_plus(query)
