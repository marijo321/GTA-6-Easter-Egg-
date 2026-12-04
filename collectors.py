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
