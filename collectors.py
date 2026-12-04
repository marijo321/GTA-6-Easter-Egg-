"""Insamlare: hämtar mysterie-trådar från Reddit, GTAForums och enskilda webbsidor
och sparar dem som ledtrådar i den lokala kunskapsbasen.

Var snäll mot sajterna: insamlarna väntar mellan anropen och hämtar bara publika sidor.
Följ respektive sajts användarvillkor.
"""

from __future__ import annotations

import os
import re
import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

import kb

USER_AGENT = "python:gta6-mysterie-ai:v0.1 (personligt forskningsskript)"
PAUSE = 1.5  # sekunder mellan anrop

DEFAULT_SUBREDDITS = ["GTA6", "GTAVI", "GTA6_mysteries", "chiliadmystery"]
DEFAULT_QUERIES = ["easter egg", "mystery", "unsolved", "secret", "clue", "cipher", "mysterium"]

_session = requests.Session()
_session.headers["User-Agent"] = USER_AGENT


# --------------------------------------------------------------------------- Reddit

class Reddit:
    """Reddit via officiellt API om REDDIT_CLIENT_ID/REDDIT_CLIENT_SECRET finns,
    annars via de publika .json-ändpunkterna (mer strikt rate-limit)."""

    def __init__(self) -> None:
        self.base = "https://www.reddit.com"
        self.suffix = ".json"
        cid, secret = os.getenv("REDDIT_CLIENT_ID"), os.getenv("REDDIT_CLIENT_SECRET")
        if cid and secret:
            r = _session.post(
                "https://www.reddit.com/api/v1/access_token",
                auth=(cid, secret), data={"grant_type": "client_credentials"}, timeout=30,
            )
            r.raise_for_status()
            _session.headers["Authorization"] = f"bearer {r.json()['access_token']}"
            self.base, self.suffix = "https://oauth.reddit.com", ""

    def get(self, path: str, **params) -> dict | list:
        time.sleep(PAUSE)
        r = _session.get(f"{self.base}{path}{self.suffix}", params={"raw_json": 1, **params}, timeout=30)
        if r.status_code == 429:
            time.sleep(int(r.headers.get("retry-after", 30)))
            return self.get(path, **params)
        r.raise_for_status()
        return r.json()

    def comments_text(self, post_id: str, limit: int = 60) -> str:
        data = self.get(f"/comments/{post_id}", limit=limit, depth=3, sort="top")
        lines: list[str] = []

        def walk(children, depth=0):
            for c in children:
                if c.get("kind") != "t1":
                    continue
                d = c["data"]
                body = (d.get("body") or "").strip()
                if body and body not in ("[deleted]", "[removed]"):
                    lines.append(f"{'  ' * depth}- u/{d.get('author')} ({d.get('score', 0)}p): {body}")
                replies = d.get("replies")
                if isinstance(replies, dict):
                    walk(replies["data"]["children"], depth + 1)

        if isinstance(data, list) and len(data) > 1:
            walk(data[1]["data"]["children"])
        return "\n".join(lines)


def collect_reddit(subreddits=None, queries=None, limit: int = 50,
                   with_comments: bool = True, time_filter: str = "year") -> int:
    reddit = Reddit()
    added = 0
    for sub in subreddits or DEFAULT_SUBREDDITS:
        for q in queries or DEFAULT_QUERIES:
            try:
                listing = reddit.get(f"/r/{sub}/search", q=q, restrict_sr=1, sort="relevance",
                                     t=time_filter, limit=min(limit, 100))
            except requests.RequestException as e:
                print(f"  r/{sub} '{q}': hoppar över ({e.__class__.__name__}: {e})"[:300])
                break  # subredditen finns troligen inte / är privat
            for child in listing.get("data", {}).get("children", []):
                p = child["data"]
                url = "https://www.reddit.com" + p["permalink"]
                body = p.get("selftext") or ""
                if p.get("url") and p["url"] != url:
                    body += f"\n\nLänk i inlägget: {p['url']}"
                if with_comments and p.get("num_comments", 0) > 0:
                    try:
                        comments = reddit.comments_text(p["id"])
                        if comments:
                            body += "\n\n--- Kommentarer ---\n" + comments
                    except requests.RequestException:
                        pass
                if kb.add_clue("reddit", f"[r/{sub}] {p['title']}", body, url=url,
                               author=p.get("author"), score=p.get("score", 0),
                               created_utc=p.get("created_utc")):
                    added += 1
            print(f"  r/{sub} '{q}': klart (totalt {added} nya)")
    return added


# ------------------------------------------------------------------------ GTAForums

def _soup(url: str) -> BeautifulSoup:
    time.sleep(PAUSE)
    r = _session.get(url, timeout=30)
    r.raise_for_status()
    return BeautifulSoup(r.text, "html.parser")


def collect_gtaforums_thread(thread_url: str, max_pages: int = 5) -> int:
    """Hämtar inläggen i en GTAForums-tråd (Invision Community) sida för sida."""
    thread_url = re.sub(r"/page/\d+/?$", "/", thread_url.split("#")[0].rstrip("/") + "/")
    added = 0
    title = None
    for page in range(1, max_pages + 1):
        url = thread_url if page == 1 else f"{thread_url}page/{page}/"
        try:
            soup = _soup(url)
        except requests.RequestException as e:
            print(f"  {url}: {e.__class__.__name__}: {e}"[:300])
            break
        if title is None:
            h1 = soup.find("h1")
            title = h1.get_text(" ", strip=True) if h1 else thread_url
        posts = soup.select("article[id^=elComment_]") or soup.select("article.cPost")
        if not posts:
            break
        for post in posts:
            content = post.select_one("[data-role=commentContent]") or post
            for q in content.select("blockquote"):  # citat av andra inlägg -> korta ner
                q.replace_with("[citat] ")
            text = content.get_text("\n", strip=True)
            author_el = post.select_one(".cAuthorPane_author, [itemprop=name]")
            post_id = (post.get("id") or "").replace("elComment_", "")
            if kb.add_clue("gtaforums", f"[GTAForums] {title}", text,
                           url=f"{thread_url}#comment-{post_id}" if post_id else url,
                           author=author_el.get_text(strip=True) if author_el else None):
                added += 1
        # Sista sidan?
        if not soup.select_one("li.ipsPagination_next:not(.ipsPagination_inactive)"):
            break
    print(f"  {title}: {added} nya inlägg")
    return added


def collect_gtaforums_forum(forum_url: str, max_threads: int = 15, pages_per_thread: int = 3) -> int:
    """Listar trådar i en forumsektion och hämtar de första `max_threads`."""
    soup = _soup(forum_url)
    links: list[str] = []
    for a in soup.select("a[href*='/topic/']"):
        href = urljoin(forum_url, a["href"]).split("?")[0].split("#")[0]
        href = re.sub(r"/page/\d+/?$", "/", href)
        if href not in links:
            links.append(href)
    added = 0
    for link in links[:max_threads]:
        added += collect_gtaforums_thread(link, max_pages=pages_per_thread)
    return added


# --------------------------------------------------------------------- Enskild sida

def collect_url(url: str, source: str = "web") -> int | None:
    soup = _soup(url)
    for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
        tag.decompose()
    title = soup.title.get_text(strip=True) if soup.title else url
    text = re.sub(r"\n{3,}", "\n\n", soup.get_text("\n", strip=True))
    return kb.add_clue(source, title, text, url=url)


# ======================================================================
# Hela den öppna webben: sökmotorer + wikis + länkföljning (crawler)
# ======================================================================

from collections import deque
from urllib.parse import parse_qs, quote, unquote, urlparse
from urllib.robotparser import RobotFileParser

# Sökfraser på flera språk – mysterier diskuteras över hela världen.
DEFAULT_WEB_QUERIES = [
    "GTA 6 unsolved mystery", "GTA VI unsolved mysteries", "GTA 6 easter eggs unsolved",
    "GTA 6 secret no one has found", "GTA 6 mystery theory", "GTA 6 cipher code solved",
    "GTA 6 mural meaning", "GTA 6 UFO", "GTA 6 bigfoot", "GTA 6 ghost", "GTA 6 cult",
    "GTA 6 datamine mystery", "GTA 6 hidden message", "GTA 6 strange encounter",
    "GTA VI Leonida secrets", "GTA 6 easter egg real life reference Florida",
    "GTA 6 easter egg reference to GTA Vice City", "GTA 6 easter egg reference to GTA San Andreas",
    "GTA 6 misterio sin resolver", "GTA 6 mystère non résolu", "GTA 6 Geheimnis ungelöst",
    "GTA 6 mistério não resolvido", "GTA 6 тайна пасхалка", "GTA 6 mysterium olöst",
    "GTA 6 mistero irrisolto", "GTA 6 tajemnica easter egg",
]

# Sajter som kräver inloggning, inte går att läsa automatiskt, eller bara är brus.
SKIP_DOMAINS = (
    "facebook.com", "instagram.com", "tiktok.com", "discord.com", "discord.gg", "x.com", "twitter.com",
    "accounts.google.com", "login.", "pinterest.", "amazon.", "ebay.", "store.steampowered.com",
    "duckduckgo.com", "bing.com", "google.com/search",
)
SKIP_EXT = re.compile(r"\.(jpe?g|png|gif|webp|svg|mp4|webm|mp3|zip|rar|7z|exe|msi|apk|pdf|iso)(\?|$)", re.I)

GTA_RE = re.compile(r"\b(gta\s*(6|vi)|grand theft auto\s*(6|vi)|leonida|vice city)\b", re.I)
MYSTERY_RE = re.compile(
    r"\b(myster\w*|easter egg\w*|secret\w*|unsolved|cipher|clue\w*|hidden|ufo\w*|alien\w*|bigfoot|ghost\w*|"
    r"cult\w*|mural\w*|datamin\w*|theor\w*|misterio\w*|mystère\w*|geheimnis\w*|mistério\w*|mistero\w*|"
    r"тайн\w*|пасхалк\w*|hemlig\w*|ledtråd\w*)\b", re.I)

_robots: dict[str, RobotFileParser | None] = {}


def _allowed(url: str) -> bool:
    """Respekterar robots.txt och hoppar över sajter som inte går/bör skrapas."""
    if SKIP_EXT.search(url) or any(d in url for d in SKIP_DOMAINS):
        return False
    p = urlparse(url)
    if p.scheme not in ("http", "https"):
        return False
    host = f"{p.scheme}://{p.netloc}"
    if host not in _robots:
        try:
            r = _session.get(host + "/robots.txt", timeout=15)
            rp = RobotFileParser()
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            _robots[host] = rp
        except requests.RequestException:
            _robots[host] = None
    rp = _robots[host]
    return rp is None or rp.can_fetch(USER_AGENT, url)


def _page_text(soup: BeautifulSoup) -> tuple[str, str]:
    title = soup.title.get_text(strip=True) if soup.title else ""
    meta = []
    for key in ("og:description", "description"):
        tag = soup.find("meta", attrs={"property": key}) or soup.find("meta", attrs={"name": key})
        if tag and tag.get("content"):
            meta.append(tag["content"].strip())
    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "form", "noscript"]):
        tag.decompose()
    text = re.sub(r"\n{3,}", "\n\n", soup.get_text("\n", strip=True))
    if meta:
        text = "\n".join(dict.fromkeys(meta)) + "\n\n" + text
    return title, text


def relevance(text: str) -> int:
    """0 = irrelevant. Kräver att GTA VI nämns och räknar mysterieord."""
    if not GTA_RE.search(text):
        return 0
    return len(MYSTERY_RE.findall(text))


# ------------------------------------------------------------------ sökmotorer

def _decode_ddg(href: str) -> str:
    if "uddg=" in href:
        return unquote(parse_qs(urlparse(href).query).get("uddg", [href])[0])
    return href


def search_web(query: str, max_results: int = 20) -> list[str]:
    """Söker på DuckDuckGo (HTML-versionen), med Bing som reserv. Returnerar URL:er."""
    urls: list[str] = []
    try:
        time.sleep(PAUSE * 2)
        r = _session.post("https://html.duckduckgo.com/html/", data={"q": query}, timeout=30)
        r.raise_for_status()
        for a in BeautifulSoup(r.text, "html.parser").select("a.result__a"):
            u = _decode_ddg(a.get("href", ""))
            if u.startswith("http") and u not in urls:
                urls.append(u)
    except requests.RequestException as e:
        print(f"  DuckDuckGo: {e.__class__.__name__}")
    if not urls:
        try:
            time.sleep(PAUSE * 2)
            r = _session.get(f"https://www.bing.com/search?q={quote(query)}&count=30", timeout=30)
            r.raise_for_status()
            for a in BeautifulSoup(r.text, "html.parser").select("li.b_algo h2 a"):
                u = a.get("href", "")
                if u.startswith("http") and u not in urls:
                    urls.append(u)
        except requests.RequestException as e:
            print(f"  Bing: {e.__class__.__name__}")
    return urls[:max_results]


def search_wiki(query: str, wiki: str = "https://gta.fandom.com", max_results: int = 20) -> list[str]:
    """Söker i en MediaWiki-wiki (t.ex. GTA Wiki på Fandom) via dess öppna API."""
    try:
        time.sleep(PAUSE)
        r = _session.get(f"{wiki}/api.php", params={
            "action": "query", "list": "search", "srsearch": query, "srlimit": max_results, "format": "json",
        }, timeout=30)
        r.raise_for_status()
        hits = r.json().get("query", {}).get("search", [])
        return [f"{wiki}/wiki/{quote(h['title'].replace(' ', '_'))}" for h in hits]
    except (requests.RequestException, ValueError) as e:
        print(f"  Wiki {wiki}: {e.__class__.__name__}")
        return []


# ---------------------------------------------------------------------- crawler

def crawl(start_urls: list[str], depth: int = 1, max_pages: int = 150,
          max_per_domain: int = 25, min_score: int = 2) -> int:
    """Besöker sidorna, sparar de relevanta och följer deras länkar `depth` steg vidare.
    Länkar följs bara från sidor som själva handlar om GTA VI-mysterier."""
    queue = deque((u, 0) for u in start_urls)
    seen: set[str] = set()
    per_domain: dict[str, int] = {}
    visited = added = 0
    while queue and visited < max_pages:
        url, d = queue.popleft()
        url = url.split("#")[0]
        if url in seen:
            continue
        seen.add(url)
        domain = urlparse(url).netloc.removeprefix("www.")
        if per_domain.get(domain, 0) >= max_per_domain or not _allowed(url):
            continue
        try:
            time.sleep(PAUSE)
            r = _session.get(url, timeout=30)
            if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
                continue
        except requests.RequestException:
            continue
        visited += 1
        per_domain[domain] = per_domain.get(domain, 0) + 1
        soup = BeautifulSoup(r.text, "html.parser")
        links = [urljoin(url, a["href"]) for a in soup.select("a[href]")]
        title, text = _page_text(soup)
        score = relevance(title + "\n" + text)
        # Sidor man nått via länkar måste själva handla om GTA VI (inte bara ha en meny som nämner spelet).
        if score < min_score or (d > 0 and not GTA_RE.search(title + " " + url)):
            continue
        if kb.add_clue("webb", f"[{domain}] {title}"[:300], text[:60000], url=url, score=score):
            added += 1
            print(f"  + ({score:>3}) {domain}: {title[:80]}")
        if d < depth:
            for link in links:
                if link.split("#")[0] not in seen and (GTA_RE.search(link) or MYSTERY_RE.search(link)
                                                       or urlparse(link).netloc.removeprefix("www.") == domain):
                    queue.append((link, d + 1))
    print(f"  Besökte {visited} sidor, sparade {added} nya.")
    return added


def collect_web(queries: list[str] | None = None, results_per_query: int = 15,
                depth: int = 1, max_pages: int = 300) -> int:
    """Söker på hela webben + GTA-wikis och följer länkarna vidare."""
    start: list[str] = []
    for q in queries or DEFAULT_WEB_QUERIES:
        found = search_web(q, results_per_query)
        print(f"  Sökning '{q}': {len(found)} träffar")
        start += [u for u in found if u not in start]
    for q in ["GTA VI easter eggs", "GTA VI mysteries", "Leonida secrets", "GTA VI myths"]:
        start += [u for u in search_wiki(q) if u not in start]
    print(f"Startar genomsökning från {len(start)} sidor (djup {depth}, max {max_pages} sidor)…")
    return crawl(start, depth=depth, max_pages=max_pages)


def collect_links_from_clues(max_pages: int = 150) -> int:
    """Följer länkar som nämns i redan insamlade inlägg (Reddit/forum -> bloggar, wikis, YouTube m.m.)."""
    urls: list[str] = []
    with kb.connect() as con:
        for (body,) in con.execute("SELECT body FROM clues WHERE source != 'webb'"):
            for u in re.findall(r"https?://[^\s)\]>\"']+", body or ""):
                u = u.rstrip(".,;:!?")
                if u not in urls and "reddit.com" not in u:
                    urls.append(u)
    print(f"Hittade {len(urls)} länkar i insamlade inlägg.")
    return crawl(urls, depth=0, max_pages=max_pages, min_score=1)
