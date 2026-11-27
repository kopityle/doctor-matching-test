from __future__ import annotations

import os
import re
from html import unescape

import requests
from bs4 import BeautifulSoup

from .matching import DoctorRecord

API_BASE = "https://interview.psyonclinic.ru/api/v1/specialists"
CATALOG_BASE = "https://interview.psyonclinic.ru/doctors"
REQUEST_TIMEOUT = 20


class DataSourceError(RuntimeError):
    pass


def get_api_key() -> str:
    key = os.getenv("MEDICAL_API_KEY", "").strip()
    if not key:
        raise DataSourceError(
            "Не задан ключ Medical API. Добавьте MEDICAL_API_KEY в .env или переменные окружения."
        )
    return key


def fetch_api_doctors(max_records: int = 200) -> list[DoctorRecord]:
    key = get_api_key()
    headers = {"Authorization": f"Bearer {key}", "Accept": "application/json"}
    records: list[DoctorRecord] = []
    page = 1
    last_page = None

    while len(records) < max_records:
        try:
            resp = requests.get(
                API_BASE,
                params={"page": page, "limit": 50},
                headers=headers,
                timeout=REQUEST_TIMEOUT,
            )
        except requests.RequestException as exc:
            raise DataSourceError(f"Не удалось подключиться к Medical API: {exc}") from exc

        if resp.status_code >= 400:
            detail = extract_api_error(resp)
            raise DataSourceError(f"Ошибка Medical API ({resp.status_code}): {detail}")

        try:
            payload = resp.json()
        except ValueError as exc:
            raise DataSourceError("Medical API вернул некорректный JSON.") from exc

        data = payload.get("data", [])
        if not isinstance(data, list):
            raise DataSourceError("Неожиданный формат ответа Medical API: поле data отсутствует или имеет неверный тип.")

        for item in data:
            records.append(map_api_record(item))
            if len(records) >= max_records:
                break

        last_page = payload.get("last_page") or page
        next_page = payload.get("next_page_url")
        if not next_page or page >= int(last_page):
            break
        page += 1

    return records


def extract_api_error(resp: requests.Response) -> str:
    try:
        payload = resp.json()
        err = payload.get("error", {})
        if isinstance(err, dict):
            return err.get("message") or err.get("code") or resp.text[:200]
    except ValueError:
        pass
    return resp.text[:200] or "неизвестная ошибка"


def map_api_record(item: dict) -> DoctorRecord:
    full_name = " ".join(
        part.strip()
        for part in [item.get("last_name"), item.get("first_name"), item.get("middle_name")]
        if part and str(part).strip()
    ).strip()
    exp = item.get("experience_years")
    try:
        exp_val = int(exp) if exp is not None else None
    except (TypeError, ValueError):
        exp_val = None
    return DoctorRecord(
        source="api",
        source_id=str(item.get("id", "")),
        full_name=full_name,
        specialty=str(item.get("specialty") or "").strip(),
        experience_years=exp_val,
        raw=item,
    )


def fetch_catalog_doctors(min_pages: int = 3) -> list[DoctorRecord]:
    records: list[DoctorRecord] = []
    seen: set[str] = set()
    last_page = min_pages

    for page in range(1, max(min_pages, last_page) + 1):
        if page > last_page:
            break
        try:
            resp = requests.get(CATALOG_BASE, params={"page": page}, timeout=REQUEST_TIMEOUT)
        except requests.RequestException as exc:
            raise DataSourceError(f"Не удалось загрузить каталог врачей (страница {page}): {exc}") from exc

        if resp.status_code >= 400:
            raise DataSourceError(f"Ошибка каталога врачей ({resp.status_code}) на странице {page}.")

        soup = BeautifulSoup(resp.text, "html.parser")
        last_page = max(last_page, detect_last_page(soup, last_page))
        cards = soup.select("article.doctor-card")
        if not cards and page <= min_pages:
            raise DataSourceError(f"Не удалось найти карточки врачей в HTML каталога на странице {page}.")

        for card in cards:
            record = parse_catalog_card(card)
            if not record:
                continue
            dedupe_key = record.url or f"{record.full_name}|{record.specialty}|{record.clinic}|{record.price}"
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            records.append(record)

        if page >= min_pages and page >= last_page:
            break

    if len(records) == 0:
        raise DataSourceError("Каталог врачей не вернул ни одной записи.")
    return records


def detect_last_page(soup: BeautifulSoup, fallback: int) -> int:
    pages = [fallback]
    for a in soup.select("a[href]"):
        href = a.get("href", "")
        m = re.search(r"[?&]page=(\d+)", href)
        if m:
            pages.append(int(m.group(1)))
    return max(pages)


def parse_catalog_card(card) -> DoctorRecord | None:
    name_el = card.select_one("h3 a") or card.select_one("h3")
    if not name_el:
        return None
    full_name = clean_text(name_el.get_text(" ", strip=True))
    href = name_el.get("href") if name_el.name == "a" else None
    if not href:
        link = card.select_one("a[href*='/doctors/']")
        href = link.get("href") if link else None

    specialty_el = card.select_one("p.text-teal-700")
    specialty = clean_text(specialty_el.get_text(" ", strip=True)) if specialty_el else ""

    experience_years = None
    for p in card.select("p"):
        text = clean_text(p.get_text(" ", strip=True))
        m = re.search(r"Стаж\s+(\d+)", text, re.IGNORECASE)
        if m:
            experience_years = int(m.group(1))
            break

    clinic = None
    clinic_el = card.select_one("p.truncate.text-sm.text-slate-600")
    if clinic_el:
        clinic = clean_text(clinic_el.get_text(" ", strip=True)) or None

    price = None
    for strong in card.select("strong"):
        text = clean_text(strong.get_text(" ", strip=True))
        if "₽" in text or re.search(r"\d", text) and "от" in text.lower():
            price = text
            break
    if not price:
        m = re.search(r"(от\s*[0-9\s]+(?:₽|руб\.?))", card.get_text(" ", strip=True), re.IGNORECASE)
        if m:
            price = clean_text(m.group(1))

    source_id = href.rstrip("/").split("/")[-1] if href else full_name
    return DoctorRecord(
        source="catalog",
        source_id=source_id,
        full_name=full_name,
        specialty=specialty,
        experience_years=experience_years,
        clinic=clinic,
        price=price,
        url=href,
    )


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", unescape(value)).strip()
