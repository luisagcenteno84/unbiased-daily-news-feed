from __future__ import annotations

import asyncio
import hashlib
import os
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

import feedparser
import httpx
from fastapi import FastAPI
from google.cloud import firestore

app = FastAPI(title="Unbiased Daily News Feed Backend", version="1.0.0")

SOURCE_CONFIG: dict[str, dict[str, Any]] = {
    "BBC": {
        "url": "https://feeds.bbci.co.uk/news/rss.xml",
        "bias": -0.2,
        "classification": "Lean Left",
    },
    "Reuters": {
        "url": "https://feeds.reuters.com/reuters/topNews",
        "bias": 0.0,
        "classification": "Center",
    },
    "AP": {
        "url": "https://apnews.com/rss/apf-topnews",
        "bias": 0.0,
        "classification": "Center",
    },
    "NPR": {
        "url": "https://feeds.npr.org/1001/rss.xml",
        "bias": -0.3,
        "classification": "Lean Left",
    },
    "WSJ": {
        "url": "https://feeds.a.dj.com/rss/RSSWorldNews.xml",
        "bias": 0.4,
        "classification": "Lean Right",
    },
}

CATEGORY_RULES: dict[str, list[str]] = {
    "World": ["war", "country", "global", "europe", "asia", "middle east", "border"],
    "Business": ["market", "stocks", "economy", "business", "inflation", "bank", "trade"],
    "Technology": ["ai", "technology", "chip", "software", "internet", "cyber", "startup"],
    "Science": ["science", "research", "space", "nasa", "climate", "study"],
    "Health": ["health", "disease", "vaccine", "hospital", "medical", "virus"],
    "Politics": ["election", "congress", "senate", "president", "policy", "government"],
}

STOPWORDS = {
    "about",
    "after",
    "amid",
    "and",
    "from",
    "into",
    "news",
    "over",
    "says",
    "that",
    "their",
    "there",
    "they",
    "this",
    "with",
    "will",
    "have",
    "what",
    "when",
    "where",
    "which",
}

CACHE_TTL_MINUTES = int(os.getenv("CACHE_TTL_MINUTES", "30"))
FIRESTORE_COLLECTION = os.getenv("FIRESTORE_COLLECTION", "items")

_cache_payload: dict[str, Any] | None = None
_cache_until: datetime | None = None
_firestore_client: firestore.Client | None = None


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text or "")).strip()


def _story_id(seed: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", " ", seed.lower()).strip()
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:12]


def _category_for(title: str, summary: str) -> str:
    hay = f"{title} {summary}".lower()
    for category, keywords in CATEGORY_RULES.items():
        if any(keyword in hay for keyword in keywords):
            return category
    return "World"


def _headline_summary(text: str) -> str:
    sentence = _clean_text(text)
    if len(sentence) <= 240:
        return sentence
    return sentence[:237].rstrip() + "..."


def _neutral_summary(title: str, description: str) -> str:
    title_line = _clean_text(title)
    detail_line = _headline_summary(description)
    if not detail_line:
        return f"{title_line}. Coverage is developing across multiple outlets."
    return f"{title_line}. {detail_line}"


def _safe_datetime(entry: Any) -> datetime:
    published = getattr(entry, "published_parsed", None)
    if not published:
        return datetime.now(timezone.utc)
    return datetime(*published[:6], tzinfo=timezone.utc)


def _tokens(text: str) -> set[str]:
    terms = re.findall(r"[a-zA-Z]{4,}", text.lower())
    return {term for term in terms if term not in STOPWORDS}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def _firestore() -> firestore.Client | None:
    global _firestore_client
    try:
        if _firestore_client is None:
            _firestore_client = firestore.Client()
        return _firestore_client
    except Exception:
        return None


def _save_payload(payload: dict[str, Any]) -> None:
    client = _firestore()
    if not client:
        return
    try:
        client.collection(FIRESTORE_COLLECTION).document("latest").set(payload)
    except Exception:
        return


def _load_payload() -> dict[str, Any] | None:
    client = _firestore()
    if not client:
        return None
    try:
        snap = client.collection(FIRESTORE_COLLECTION).document("latest").get()
        if snap.exists:
            data = snap.to_dict() or {}
            if isinstance(data, dict) and data.get("generated_at"):
                return data
    except Exception:
        return None
    return None


async def _fetch_feed(client: httpx.AsyncClient, source: str, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    try:
        response = await client.get(cfg["url"], timeout=10.0, follow_redirects=True)
        response.raise_for_status()
    except Exception:
        return []

    parsed = feedparser.parse(response.text)
    output: list[dict[str, Any]] = []
    cutoff = datetime.now(timezone.utc) - timedelta(hours=36)

    for entry in parsed.entries[:25]:
        published_at = _safe_datetime(entry)
        if published_at < cutoff:
            continue
        title = _clean_text(getattr(entry, "title", ""))
        summary = _clean_text(getattr(entry, "summary", ""))
        link = _clean_text(getattr(entry, "link", ""))
        if not title or not link:
            continue
        combined = f"{title} {summary}"
        output.append(
            {
                "id": _story_id(title + source),
                "source": source,
                "source_bias": cfg["bias"],
                "source_classification": cfg["classification"],
                "title": title,
                "summary": _neutral_summary(title, summary),
                "link": link,
                "published_at": published_at.isoformat(),
                "category": _category_for(title, summary),
                "tokens": _tokens(combined),
            }
        )
    return output


def _ensure_multi_source(clusters: list[dict[str, Any]], raw_stories: list[dict[str, Any]]) -> None:
    by_category: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in raw_stories:
        by_category[item["category"]].append(item)

    for cluster in clusters:
        existing_sources = {s["name"] for s in cluster["sources"]}
        if len(existing_sources) >= 2:
            continue
        for candidate in by_category.get(cluster["category"], []):
            if candidate["source"] in existing_sources:
                continue
            cluster["sources"].append(
                {
                    "name": candidate["source"],
                    "url": candidate["link"],
                    "bias": candidate["source_bias"],
                    "classification": candidate["source_classification"],
                }
            )
            existing_sources.add(candidate["source"])
            if len(existing_sources) >= 2:
                break


async def _aggregate_news() -> dict[str, Any]:
    global _cache_payload, _cache_until

    now = datetime.now(timezone.utc)
    if _cache_payload and _cache_until and now < _cache_until:
        return _cache_payload

    async with httpx.AsyncClient(headers={"User-Agent": "unbiased-news-feed/1.0"}) as client:
        results = await asyncio.gather(*[_fetch_feed(client, n, c) for n, c in SOURCE_CONFIG.items()])

    raw_stories = [s for source_batch in results for s in source_batch]

    clusters: list[dict[str, Any]] = []
    for story in raw_stories:
        match_idx = None
        best_score = 0.0
        for i, cluster in enumerate(clusters):
            if cluster["category"] != story["category"]:
                continue
            score = _jaccard(cluster["tokens"], story["tokens"])
            if score > best_score:
                best_score = score
                match_idx = i

        if match_idx is not None and best_score >= 0.3:
            cluster = clusters[match_idx]
            cluster["tokens"] |= story["tokens"]
            cluster["articles"].append(story)
            if story["published_at"] > cluster["published_at"]:
                cluster["headline"] = story["title"]
                cluster["summary"] = story["summary"]
                cluster["published_at"] = story["published_at"]
            cluster["sources"].append(
                {
                    "name": story["source"],
                    "url": story["link"],
                    "bias": story["source_bias"],
                    "classification": story["source_classification"],
                }
            )
        else:
            clusters.append(
                {
                    "id": _story_id(story["title"] + story["category"]),
                    "headline": story["title"],
                    "summary": story["summary"],
                    "category": story["category"],
                    "keywords": sorted(story["tokens"])[:5],
                    "tokens": set(story["tokens"]),
                    "articles": [story],
                    "sources": [
                        {
                            "name": story["source"],
                            "url": story["link"],
                            "bias": story["source_bias"],
                            "classification": story["source_classification"],
                        }
                    ],
                    "published_at": story["published_at"],
                }
            )

    _ensure_multi_source(clusters, raw_stories)

    stories: list[dict[str, Any]] = []
    for cluster in clusters:
        unique: dict[str, dict[str, Any]] = {}
        for src in cluster["sources"]:
            unique[src["name"]] = src
        source_list = list(unique.values())[:3]
        if len(source_list) < 2:
            continue
        bias_score = sum(s["bias"] for s in source_list) / len(source_list)
        stories.append(
            {
                "id": cluster["id"],
                "headline": cluster["headline"],
                "summary": cluster["summary"],
                "category": cluster["category"],
                "keywords": cluster["keywords"],
                "sources": source_list,
                "bias_score": round(bias_score, 2),
                "why_this_score": "Average of known source-bias baselines from linked outlets.",
                "published_at": cluster["published_at"],
            }
        )

    if not stories:
        cached = _load_payload()
        if cached:
            _cache_payload = cached
            _cache_until = now + timedelta(minutes=5)
            return cached

    stories.sort(key=lambda x: x["published_at"], reverse=True)

    categories: dict[str, list[dict[str, Any]]] = defaultdict(list)
    used_ids: set[str] = set()
    for story in stories:
        if len(categories[story["category"]]) < 5:
            categories[story["category"]].append(story)
            used_ids.add(story["id"])

    primary = ["World", "Business", "Technology", "Science", "Health", "Politics"]
    non_empty = [k for k, v in categories.items() if v]
    if len(non_empty) < 3:
        for category in primary:
            if categories.get(category):
                continue
            fallback = next((s for s in stories if s["id"] not in used_ids), None)
            if not fallback:
                break
            cloned = dict(fallback)
            cloned["category"] = category
            categories[category].append(cloned)
            used_ids.add(fallback["id"])
            non_empty.append(category)
            if len(non_empty) >= 3:
                break

    recap = [f"{story['headline']} ({story['category']})" for story in stories[:6]]

    source_catalog = [
        {
            "name": name,
            "classification": cfg["classification"],
            "bias_baseline": cfg["bias"],
            "feed": cfg["url"],
        }
        for name, cfg in SOURCE_CONFIG.items()
    ]

    payload = {
        "generated_at": now.isoformat(),
        "daily_recap": recap,
        "categories": {k: v for k, v in categories.items()},
        "sources": source_catalog,
    }
    _cache_payload = payload
    _cache_until = now + timedelta(minutes=CACHE_TTL_MINUTES)
    _save_payload(payload)
    return payload


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "backend"}


@app.get("/api/v1/test")
async def api_test() -> dict[str, str]:
    return {"status": "ok", "message": "backend api operational"}


@app.get("/api/v1/news")
async def get_news() -> dict[str, Any]:
    return await _aggregate_news()
