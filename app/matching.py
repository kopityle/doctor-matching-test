from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher


@dataclass
class DoctorRecord:
    source: str
    source_id: str
    full_name: str
    specialty: str
    experience_years: int | None
    clinic: str | None = None
    price: str | None = None
    url: str | None = None
    raw: dict | None = None

    @property
    def name_key(self) -> str:
        return normalize_name(self.full_name)

    @property
    def specialty_key(self) -> str:
        return normalize_specialty(self.specialty)

    @property
    def name_tokens(self) -> set[str]:
        return set(self.name_key.split())


def normalize_text(value: str | None) -> str:
    if not value:
        return ""
    value = value.lower().replace("ё", "е")
    value = re.sub(r"[^a-zа-я0-9\s-]", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value


def normalize_name(name: str | None) -> str:
    text = normalize_text(name)
    parts = [p for p in re.split(r"[\s-]+", text) if p]
    return " ".join(sorted(parts))


def normalize_specialty(value: str | None) -> str:
    text = normalize_text(value)
    aliases = {
        "врач терапевт": "терапевт",
        "врач педиатр": "педиатр",
        "стоматолог терапевт": "стоматолог",
        "стоматолог хирург": "стоматолог",
        "врач дерматовенеролог": "дерматолог",
        "дерматовенеролог": "дерматолог",
        "акушер гинеколог": "гинеколог",
        "врач невролог": "невролог",
    }
    return aliases.get(text, text)


def name_similarity(a: DoctorRecord, b: DoctorRecord) -> float:
    if not a.name_key or not b.name_key:
        return 0.0
    ratio = SequenceMatcher(None, a.name_key, b.name_key).ratio()
    token_overlap = 0.0
    if a.name_tokens and b.name_tokens:
        overlap = len(a.name_tokens & b.name_tokens)
        token_overlap = overlap / max(len(a.name_tokens), len(b.name_tokens))
    return max(ratio, token_overlap)


def specialty_similarity(a: DoctorRecord, b: DoctorRecord) -> float:
    if not a.specialty_key or not b.specialty_key:
        return 0.0
    if a.specialty_key == b.specialty_key:
        return 1.0
    if a.specialty_key in b.specialty_key or b.specialty_key in a.specialty_key:
        return 0.9
    return SequenceMatcher(None, a.specialty_key, b.specialty_key).ratio()


def status_label(status: str, source: str | None = None) -> str:
    if status == "matched":
        return "Совпало"
    if status == "possible":
        return "Возможно совпадение"
    if status == "api_only":
        return "Только в Medical API"
    if status == "catalog_only":
        return "Только в каталоге врачей"
    return status


def compare_field(api_value, catalog_value, label: str) -> dict:
    same = str(api_value or "").strip().lower() == str(catalog_value or "").strip().lower()
    return {
        "label": label,
        "api": api_value,
        "catalog": catalog_value,
        "different": not same,
    }


def build_match(api: DoctorRecord, catalog: DoctorRecord, status: str, score: float, reason: str | None = None) -> dict:
    fields = [
        compare_field(api.full_name, catalog.full_name, "ФИО"),
        compare_field(api.specialty, catalog.specialty, "Специальность"),
        compare_field(
            f"{api.experience_years} лет" if api.experience_years is not None else None,
            f"{catalog.experience_years} лет" if catalog.experience_years is not None else None,
            "Стаж",
        ),
    ]
    return {
        "status": status,
        "status_label": status_label(status),
        "score": round(score, 3),
        "reason": reason,
        "api": asdict(api),
        "catalog": asdict(catalog),
        "fields": fields,
    }


def build_single(record: DoctorRecord) -> dict:
    status = "api_only" if record.source == "api" else "catalog_only"
    fields = [
        {"label": "ФИО", "api": record.full_name if record.source == "api" else None, "catalog": record.full_name if record.source == "catalog" else None, "different": True},
        {"label": "Специальность", "api": record.specialty if record.source == "api" else None, "catalog": record.specialty if record.source == "catalog" else None, "different": True},
        {"label": "Стаж", "api": (f"{record.experience_years} лет" if record.experience_years is not None else None) if record.source == "api" else None, "catalog": (f"{record.experience_years} лет" if record.experience_years is not None else None) if record.source == "catalog" else None, "different": True},
    ]
    return {
        "status": status,
        "status_label": status_label(status),
        "score": 1.0 if status in {"api_only", "catalog_only"} else 0.0,
        "reason": None,
        "api": asdict(record) if record.source == "api" else None,
        "catalog": asdict(record) if record.source == "catalog" else None,
        "fields": fields,
    }


def match_records(api_records: list[DoctorRecord], catalog_records: list[DoctorRecord]) -> list[dict]:
    pairs = []
    for i, api in enumerate(api_records):
        for j, cat in enumerate(catalog_records):
            n_sim = name_similarity(api, cat)
            s_sim = specialty_similarity(api, cat)
            if n_sim < 0.55 or s_sim < 0.65:
                continue
            score = n_sim * 0.72 + s_sim * 0.28
            pairs.append((score, n_sim, s_sim, i, j))
    pairs.sort(reverse=True)

    used_api: set[int] = set()
    used_cat: set[int] = set()
    results: list[dict] = []

    for score, n_sim, s_sim, i, j in pairs:
        if i in used_api or j in used_cat:
            continue
        api = api_records[i]
        cat = catalog_records[j]
        exact_name = api.name_key == cat.name_key
        exact_spec = api.specialty_key == cat.specialty_key
        close_name = n_sim >= 0.9
        close_spec = s_sim >= 0.9

        if exact_name and exact_spec:
            status = "matched"
            reason = None
        elif score >= 0.84 and close_name and close_spec:
            status = "possible"
            reason = build_reason(api, cat, n_sim, s_sim)
        elif score >= 0.78 and (exact_name or exact_spec):
            status = "possible"
            reason = build_reason(api, cat, n_sim, s_sim)
        else:
            continue

        used_api.add(i)
        used_cat.add(j)
        results.append(build_match(api, cat, status, score, reason))

    for i, api in enumerate(api_records):
        if i not in used_api:
            results.append(build_single(api))
    for j, cat in enumerate(catalog_records):
        if j not in used_cat:
            results.append(build_single(cat))

    status_order = {"matched": 0, "possible": 1, "api_only": 2, "catalog_only": 3}
    results.sort(key=lambda r: (status_order.get(r["status"], 9), -(r.get("score") or 0), display_name(r).lower()))
    return results


def build_reason(api: DoctorRecord, catalog: DoctorRecord, n_sim: float, s_sim: float) -> str:
    reasons = []
    if api.name_key != catalog.name_key:
        reasons.append(f"ФИО похожи, но написание отличается ({api.full_name} / {catalog.full_name})")
    if api.specialty_key != catalog.specialty_key:
        reasons.append(f"специальности близки ({api.specialty} / {catalog.specialty})")
    if api.experience_years is not None and catalog.experience_years is not None and api.experience_years != catalog.experience_years:
        reasons.append(f"стаж различается ({api.experience_years} лет / {catalog.experience_years} лет)")
    if not reasons:
        reasons.append(f"совпадение не точное: сходство ФИО {n_sim:.0%}, специальности {s_sim:.0%}")
    return "; ".join(reasons)


def display_name(result: dict) -> str:
    for side in ("api", "catalog"):
        rec = result.get(side)
        if rec and rec.get("full_name"):
            return rec["full_name"]
    return ""
