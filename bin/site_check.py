"""Offline validation of the generated static site."""

import hashlib
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

REQUIRED = (
    ".nojekyll",
    "404.html",
    "CNAME",
    "datenschutz.html",
    "impressum.html",
    "index.html",
    "licenses/icons.txt",
    "robots.txt",
)
NOT_FOUND = "404.html"
WEEKDAYS = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")
LOCAL_META = ("og:image",)


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.ids = set()
        self.links = []
        self.resources = []
        self.meta = {}
        self.canonical = None
        self.json_ld = []
        self._in_json_ld = False
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if tag == "meta":
            key = attrs.get("property") or attrs.get("name") or attrs.get("http-equiv")
            if key:
                self.meta[key] = attrs.get("content") or ""
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonical = attrs.get("href")
        elif tag in ("a", "link") and attrs.get("href"):
            self.links.append(attrs["href"])
            if tag == "link":
                self.resources.append(attrs["href"])
        if attrs.get("src"):
            self.links.append(attrs["src"])
            self.resources.append(attrs["src"])
        self._in_json_ld = tag == "script" and attrs.get("type") == "application/ld+json"

    def handle_data(self, data):
        if self._in_json_ld:
            self.json_ld.append(data)

    def handle_endtag(self, tag):
        self._in_json_ld = False


def problems(root):
    root = Path(root)
    missing = [f"{name}: required file is missing" for name in REQUIRED if not (root / name).is_file()]
    if missing:
        return missing
    base = f"https://{(root / 'CNAME').read_text(encoding='utf-8').strip()}/"
    pages = {path.name: Page(path.read_text(encoding="utf-8")) for path in sorted(root.glob("*.html"))}
    found = []
    for name, page in pages.items():
        found += [f"{name}: {text}" for text in _page_problems(root, base, name, page, pages)]
    for sheet in sorted(root.glob("*.css")):
        for url in re.findall(r"url\(\s*[\"']?([^\"')]+)", sheet.read_text(encoding="utf-8")):
            if not url.startswith(("#", "data:")):
                found += [f"{sheet.name}: {text}" for text in _target_problems(root, sheet.name, url, pages)]
    found += _hours_problems(root, pages["index.html"])
    return found


def _page_problems(root, base, name, page, pages):
    found = []
    for header in ("Content-Security-Policy", "referrer"):
        if not page.meta.get(header):
            found.append(f"missing meta {header}")
    blocked = re.search(r"^Disallow: /$", (root / "robots.txt").read_text(encoding="utf-8"), re.M)
    if blocked and "noindex" not in page.meta.get("robots", ""):
        found.append("indexable although robots.txt blocks the site")
    if name != NOT_FOUND:
        own = base if name == "index.html" else base + name
        if page.canonical != own:
            found.append(f"canonical is not {own}")
        if page.meta.get("og:url") != own:
            found.append(f"og:url is not {own}")
    for url in page.resources:
        if urlsplit(url).netloc:
            found.append(f"third-party resource: {url}")
    local = [url for url in page.links if not urlsplit(url).scheme and not urlsplit(url).netloc]
    for key in LOCAL_META:
        url = page.meta.get(key)
        if url and url.startswith(base):
            found += _target_problems(root, name, url[len(base) - 1:], pages)
        else:
            found.append(f"{key} is not below {base}")
    for url in local:
        if name == NOT_FOUND and not url.startswith(("/", "#")):
            found.append(f"relative URL breaks on nested paths: {url}")
        else:
            found += _target_problems(root, name, url, pages)
    return found


def _target_problems(root, source, url, pages):
    parts = urlsplit(url)
    path = unquote(parts.path)
    if path.startswith("/"):
        name = path.lstrip("/") or "index.html"
    else:
        name = path or source
    target = root / name
    if not target.resolve().is_relative_to(root.resolve()) or not target.is_file():
        return [f"missing target: {url}"]
    if parts.fragment and name in pages and parts.fragment not in pages[name].ids:
        return [f"missing anchor: {url}"]
    if parts.query.startswith("v="):
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        if not parts.query[2:] or not digest.startswith(parts.query[2:]):
            return [f"stale content hash: {url}"]
    return []


def _hours_problems(root, index):
    script = re.fullmatch(r"window\.HOURS=(\{.*\});\s*", (root / "hours.js").read_text(encoding="utf-8"), re.S)
    if not script:
        return ["hours.js: not a window.HOURS assignment"]
    try:
        hours = json.loads(script[1])
        data = json.loads("".join(index.json_ld))
        shown = sorted(
            (WEEKDAYS.index(entry["dayOfWeek"]), entry["opens"], entry["closes"])
            for entry in data["openingHoursSpecification"]
        )
        used = sorted((int(day), opens, closes) for day, slots in hours.items() for opens, closes in slots)
    except (KeyError, TypeError, ValueError) as error:
        return [f"opening hours: unreadable data ({type(error).__name__})"]
    return [] if shown == used else ["hours.js: differs from the opening hours in index.html"]
