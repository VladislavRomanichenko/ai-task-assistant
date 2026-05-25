from __future__ import annotations

import json
import re
from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import dateparser
from langchain_core.tools import tool
from pydantic import BaseModel

from app.agents.prompts import DATE_NORMALIZE_SYSTEM
from app.llm.interface import LLMInterface


WEEKDAYS_RU = {
    "понедельник": 0,
    "вторник": 1,
    "среда": 2,
    "среду": 2,
    "среды": 2,
    "четверг": 3,
    "пятница": 4,
    "пятницу": 4,
    "пятницы": 4,
    "суббота": 5,
    "субботу": 5,
    "субботы": 5,
    "воскресенье": 6,
    "воскресенья": 6,
}

DAY_PARTS_RU = {
    "утром": time(9, 0),
    "утро": time(9, 0),
    "утра": time(9, 0),
    "днём": time(13, 0),
    "днем": time(13, 0),
    "день": time(13, 0),
    "вечером": time(18, 0),
    "вечер": time(18, 0),
    "вечера": time(18, 0),
    "ночью": time(22, 0),
    "ночь": time(22, 0),
    "ночи": time(22, 0),
}


class DateResolution(BaseModel):
    input: str
    resolved_datetime: datetime | None = None
    confidence: str
    source_text: str
    needs_clarification: bool = False
    method: str = "unknown"

    def to_payload(self) -> dict:
        return {
            "input": self.input,
            "resolvedDateTime": self.resolved_datetime.isoformat() if self.resolved_datetime else None,
            "confidence": self.confidence,
            "sourceText": self.source_text,
            "needsClarification": self.needs_clarification,
            "method": self.method,
        }


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _extract_time(text: str) -> tuple[time | None, str]:
    match = re.search(r"(?:в|во)?\s*(\d{1,2})[:.](\d{2})", text)
    if match:
        h, m = int(match.group(1)), int(match.group(2))
        if 0 <= h < 24 and 0 <= m < 60:
            cleaned = re.sub(r"(?:в|во)?\s*\d{1,2}[:.]\d{2}", " ", text).strip()
            return time(h, m), cleaned
    match_h = re.search(r"в\s+(\d{1,2})\s*(час|часа|часов)?\b", text)
    if match_h:
        h = int(match_h.group(1))
        if 0 <= h < 24:
            cleaned = re.sub(r"в\s+\d{1,2}\s*(час|часа|часов)?\b", " ", text).strip()
            return time(h, 0), cleaned
    for word, value in DAY_PARTS_RU.items():
        if re.search(rf"\b{word}\b", text):
            cleaned = re.sub(rf"\b{word}\b", " ", text).strip()
            return value, cleaned
    return None, text


def _next_weekday(base: datetime, weekday: int, force_next_week: bool) -> datetime:
    days_ahead = (weekday - base.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7 if force_next_week else 7
    elif force_next_week and days_ahead < 7:
        days_ahead += 7
    return (base + timedelta(days=days_ahead)).replace(hour=0, minute=0, second=0, microsecond=0)


def _resolve_relative(text: str, now: datetime) -> tuple[datetime | None, str]:
    norm = _normalize_text(text)
    if not norm:
        return None, "empty"
    parsed_time, remainder = _extract_time(norm)
    remainder = _normalize_text(remainder)

    base_date: datetime | None = None
    method = "unknown"

    if remainder in {"сегодня", "сегодняшний день", "сегодняшний", ""}:
        if remainder == "" and parsed_time is None:
            return None, "empty_remainder"
        base_date = now.replace(hour=0, minute=0, second=0, microsecond=0)
        method = "today"
    elif remainder in {"завтра", "завтрашний день", "завтрашний"}:
        base_date = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        method = "tomorrow"
    elif remainder == "послезавтра":
        base_date = (now + timedelta(days=2)).replace(hour=0, minute=0, second=0, microsecond=0)
        method = "day_after_tomorrow"
    else:
        m = re.match(
            r"через\s+(\d+)?\s*(минут[уы]?|минут|час[аов]?|час|день|дня|дней|сутки|неделю|недел[июяь]|недели|месяц[а]?|месяцев|год[а]?|лет)\b",
            remainder,
        )
        if m:
            n_str = m.group(1)
            n = int(n_str) if n_str else 1
            unit = m.group(2)
            if unit.startswith("минут"):
                resolved = now + timedelta(minutes=n)
                return resolved, "in_minutes"
            if unit.startswith("час"):
                resolved = now + timedelta(hours=n)
                return resolved, "in_hours"
            if unit in {"день", "дня", "дней", "сутки"}:
                base_date = (now + timedelta(days=n)).replace(hour=0, minute=0, second=0, microsecond=0)
                method = "in_days"
            elif unit.startswith("недел"):
                base_date = (now + timedelta(weeks=n)).replace(hour=0, minute=0, second=0, microsecond=0)
                method = "in_weeks"
            elif unit.startswith("месяц"):
                base_date = (now + timedelta(days=30 * n)).replace(hour=0, minute=0, second=0, microsecond=0)
                method = "in_months"
            elif unit.startswith("год") or unit.startswith("лет"):
                base_date = (now + timedelta(days=365 * n)).replace(hour=0, minute=0, second=0, microsecond=0)
                method = "in_years"

    if base_date is None:
        force_next = bool(re.search(r"\b(следующ\w+|на\s+следующ\w+|в\s+следующ\w+|на\s+будущ\w+|в\s+будущ\w+)\b", remainder))
        weekday_text = re.sub(r"\b(следующ\w+|на\s+следующ\w+|в\s+следующ\w+|на\s+будущ\w+|в\s+будущ\w+|эт\w+|ближайш\w+|в|во|на|к)\b", " ", remainder)
        weekday_text = _normalize_text(weekday_text)
        for word, weekday in WEEKDAYS_RU.items():
            if re.search(rf"\b{word}\b", weekday_text):
                base_date = _next_weekday(now, weekday, force_next)
                method = "weekday_next" if force_next else "weekday_upcoming"
                break

    if base_date is None:
        dp_settings: dict[str, Any] = {
            "TIMEZONE": str(now.tzinfo),
            "TO_TIMEZONE": str(now.tzinfo),
            "RETURN_AS_TIMEZONE_AWARE": True,
            "PREFER_DATES_FROM": "future",
            "RELATIVE_BASE": now,
        }
        parsed = dateparser.parse(text, languages=["ru", "en"], settings=dp_settings)
        if parsed is not None:
            return _combine(parsed, parsed_time, now), "dateparser"
        return None, "unresolved"

    return _combine(base_date, parsed_time, now), method


def _combine(date_part: datetime, t: time | None, now: datetime) -> datetime:
    if t is None:
        if date_part.hour == 0 and date_part.minute == 0 and date_part.second == 0:
            return date_part.replace(hour=now.hour, minute=now.minute, second=0, microsecond=0)
        return date_part
    return date_part.replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)


class DateNormalizationTool:
    @staticmethod
    def unresolved(text: str) -> DateResolution:
        return DateResolution(
            input=text,
            resolved_datetime=None,
            confidence="low",
            source_text=text,
            needs_clarification=True,
            method="unresolved",
        )


@tool("normalize_datetime_tool")
async def normalize_datetime_tool(text: str, timezone: str = "Europe/Moscow", now_iso: str | None = None) -> dict:
    """Normalize natural date phrase to ISO datetime"""
    tz = ZoneInfo(timezone)
    now = datetime.fromisoformat(now_iso) if now_iso else datetime.now(tz)
    if now.tzinfo is None:
        now = now.replace(tzinfo=tz)
    now = now.astimezone(tz)

    if not text or not text.strip():
        return DateNormalizationTool.unresolved(text or "").to_payload()

    resolved, method = _resolve_relative(text, now)
    if resolved is not None:
        if resolved.tzinfo is None:
            resolved = resolved.replace(tzinfo=tz)
        resolved = resolved.astimezone(tz)
        confidence = "high" if method not in {"unresolved", "dateparser"} else "medium"
        return DateResolution(
            input=text,
            resolved_datetime=resolved,
            confidence=confidence,
            source_text=text,
            needs_clarification=False,
            method=method,
        ).to_payload()

    llm_resolved = await _llm_resolve(text, now, tz)
    if llm_resolved is not None:
        return DateResolution(
            input=text,
            resolved_datetime=llm_resolved,
            confidence="medium",
            source_text=text,
            needs_clarification=False,
            method="llm",
        ).to_payload()

    return DateNormalizationTool.unresolved(text).to_payload()


async def _llm_resolve(text: str, now: datetime, tz: ZoneInfo) -> datetime | None:
    llm = LLMInterface()
    system = {"role": "system", "content": DATE_NORMALIZE_SYSTEM}
    user = {
        "role": "user",
        "content": (
            f"timezone={tz}\n"
            f"now_iso={now.isoformat()}\n"
            f"text={text}"
        ),
    }
    try:
        raw = await llm.chat_completion([system, user], temperature=0)
        payload = _safe_json_loads(raw)
        iso = payload.get("resolvedDateTime")
        if not isinstance(iso, str) or not iso.strip():
            return None
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=tz)
        return dt.astimezone(tz)
    except Exception:
        return None


def _safe_json_loads(text: str) -> dict:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`").replace("json", "", 1).strip()
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if not m:
        raise ValueError("No JSON object in tool output")
    data = json.loads(m.group(0))
    if not isinstance(data, dict):
        raise ValueError("Tool output JSON is not object")
    return data
