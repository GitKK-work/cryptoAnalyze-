"""Normalize news into news_items rows, with robust dedup.

Two-layer dedup (方案 §6.1):
- url_canonical: the URL with tracking params (utm_*, fbclid, ...) stripped and
  normalized, so the same article via different links collapses to one row.
- content_hash: hash of (normalized title + summary), catching the same story
  re-published across outlets under different URLs.
"""

from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

_TRACKING_PREFIXES = ("utm_",)
_TRACKING_KEYS = {"fbclid", "gclid", "ref", "ref_src", "spm", "source", "cmp"}


def canonicalize_url(url: str) -> str:
    """Lowercase host, drop fragment, strip tracking query params, sort the rest."""
    parsed = urlparse(url.strip())
    netloc = parsed.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    kept = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if not k.lower().startswith(_TRACKING_PREFIXES) and k.lower() not in _TRACKING_KEYS
    ]
    query = urlencode(sorted(kept))
    path = parsed.path.rstrip("/") or "/"
    return urlunparse((parsed.scheme.lower(), netloc, path, "", query, ""))


def content_hash(title: str, summary: str | None) -> str:
    norm = re.sub(r"\s+", " ", f"{title} {summary or ''}").strip().lower()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def _to_dt(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, int | float):
        return datetime.fromtimestamp(int(value), tz=UTC)
    try:
        # ISO 8601, tolerate trailing Z.
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def parse_cryptopanic(payload: dict, *, token_id: int | None = None) -> list[dict]:
    """CryptoPanic `/posts/` response -> news_items rows.

    Shape: {"results": [{"title","url","source":{"title"},"published_at", ...}]}.
    """
    rows: list[dict] = []
    seen: set[str] = set()
    for post in payload.get("results", []):
        url = post.get("url")
        title = post.get("title")
        if not url or not title:
            continue
        canon = canonicalize_url(url)
        if canon in seen:
            continue
        seen.add(canon)
        src = post.get("source") or {}
        summary = post.get("description") or post.get("body")
        rows.append(
            {
                "token_id": token_id,
                "title": title,
                "url": url,
                "url_canonical": canon,
                "content_hash": content_hash(title, summary),
                "source": src.get("title") or src.get("domain") or "cryptopanic",
                "published_at": _to_dt(post.get("published_at")),
                "summary": summary,
                "sentiment": None,
                "importance": None,
                "raw": post,
            }
        )
    return rows


def dedupe_by_content(rows: list[dict]) -> list[dict]:
    """Collapse rows sharing a content_hash (same story across outlets)."""
    seen: set[str] = set()
    out: list[dict] = []
    for r in rows:
        h = r.get("content_hash")
        if h and h in seen:
            continue
        if h:
            seen.add(h)
        out.append(r)
    return out


def _rss_dt(value: str | None) -> datetime | None:
    """Parse an RSS pubDate (RFC 822, e.g. 'Thu, 11 Jun 2026 12:57:56 +0000')."""
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def parse_rss(xml_bytes: bytes | str, *, source: str, token_id: int | None = None) -> list[dict]:
    """Parse a standard RSS 2.0 feed (CoinDesk, CoinTelegraph, ...) into news_items rows.

    Namespace-agnostic: matches local tag names so feeds with content:/dc: prefixes work.
    `source` labels the outlet; dedup is on canonical URL within this feed.
    """
    data = xml_bytes.encode("utf-8") if isinstance(xml_bytes, str) else xml_bytes
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return []

    def _text(item: ET.Element, name: str) -> str | None:
        for child in item:
            if child.tag.split("}")[-1] == name and child.text:
                return child.text.strip()
        return None

    rows: list[dict] = []
    seen: set[str] = set()
    for item in root.iter("item"):
        title = _text(item, "title")
        url = _text(item, "link")
        if not title or not url:
            continue
        canon = canonicalize_url(url)
        if canon in seen:
            continue
        seen.add(canon)
        summary = _text(item, "description")
        rows.append(
            {
                "token_id": token_id,
                "title": title,
                "url": url,
                "url_canonical": canon,
                "content_hash": content_hash(title, summary),
                "source": source,
                "published_at": _rss_dt(_text(item, "pubDate")),
                "summary": summary,
                "sentiment": None,
                "importance": None,
                "raw": {"title": title, "link": url, "description": summary},
            }
        )
    return rows


def filter_by_keywords(rows: list[dict], keywords: list[str]) -> list[dict]:
    """Keep rows whose title or summary mentions any keyword (case-insensitive).

    Empty keywords => return all rows (whole-market feed, no token filter).
    """
    if not keywords:
        return rows
    needles = [k.lower() for k in keywords if k]
    out = []
    for r in rows:
        hay = f"{r.get('title', '')} {r.get('summary') or ''}".lower()
        if any(n in hay for n in needles):
            out.append(r)
    return out
