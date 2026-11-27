from __future__ import annotations

import os
import time
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .data_sources import DataSourceError, fetch_api_doctors, fetch_catalog_doctors
from .matching import match_records

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR.parent / ".env")

app = FastAPI(title="Сопоставление врачей")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def load_data() -> dict:
    started = time.perf_counter()
    api_records = fetch_api_doctors(max_records=200)
    catalog_records = fetch_catalog_doctors(min_pages=3)
    matches = match_records(api_records, catalog_records)
    counts = {
        "all": len(matches),
        "matched": sum(1 for r in matches if r["status"] == "matched"),
        "possible": sum(1 for r in matches if r["status"] == "possible"),
        "api_only": sum(1 for r in matches if r["status"] == "api_only"),
        "catalog_only": sum(1 for r in matches if r["status"] == "catalog_only"),
    }
    return {
        "matches": matches,
        "counts": counts,
        "meta": {
            "api_count": len(api_records),
            "catalog_count": len(catalog_records),
            "duration_ms": int((time.perf_counter() - started) * 1000),
        },
    }


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "index.html")


@app.get("/api/data")
async def data() -> JSONResponse:
    try:
        payload = load_data()
        return JSONResponse({"ok": True, **payload})
    except DataSourceError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse(
            {"ok": False, "error": f"Неожиданная ошибка при загрузке данных: {exc}"},
            status_code=500,
        )


@app.get("/health")
async def health() -> dict:
    return {"ok": True}
