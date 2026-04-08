from __future__ import annotations

import os
from datetime import datetime
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.templating import Jinja2Templates

app = FastAPI(title="Unbiased Daily News Feed Frontend", version="1.0.0")
templates = Jinja2Templates(directory="app/templates")

BACKEND_URL = os.getenv("BACKEND_URL", "http://backend:8080").rstrip("/")


async def _news_payload() -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            res = await client.get(f"{BACKEND_URL}/api/v1/news")
            res.raise_for_status()
            return res.json()
    except Exception:
        return {
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "daily_recap": ["Live news feed is temporarily unavailable."],
            "categories": {},
            "sources": [],
        }


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "frontend"}


@app.get("/api/v1/test")
async def api_test() -> dict[str, str]:
    return {"status": "ok", "message": "frontend api operational"}


@app.get("/")
async def root(request: Request):
    payload = await _news_payload()
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "generated_at": payload.get("generated_at", ""),
            "daily_recap": payload.get("daily_recap", []),
            "categories": payload.get("categories", {}),
            "sources": payload.get("sources", []),
            "today": datetime.utcnow().strftime("%A, %B %d, %Y"),
        },
    )
