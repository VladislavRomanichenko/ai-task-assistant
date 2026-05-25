from __future__ import annotations

import re
from datetime import datetime
from typing import Any


_CJK_PATTERN = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")

_PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def contains_cjk(text: str) -> bool:
    """
    Функция проверяет есть ли в тексте иероглифы или другие не русские символы
    """
    return bool(_CJK_PATTERN.search(text or ""))


def is_clean_title(value: Any) -> bool:
    """
    Функция проверяет что title задачи не пустой и без иероглифов
    """
    return isinstance(value, str) and bool(value.strip()) and not contains_cjk(value)


def task_sort_key(task: dict[str, Any]) -> tuple[int, str]:
    """
    Функция отдаёт ключ сортировки задачи по приоритету и дедлайну
    """
    prio = _PRIORITY_ORDER.get(str(task.get("priority") or "medium"), 1)
    deadline = str(task.get("deadline") or "9999-12-31")
    return (prio, deadline)


def format_deadline(value: Any) -> str | None:
    """
    Функция превращает ISO дедлайн в человекочитаемую форму
    """
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        return None
    months = [
        "января", "февраля", "марта", "апреля", "мая", "июня",
        "июля", "августа", "сентября", "октября", "ноября", "декабря",
    ]
    base = f"{dt.day} {months[dt.month - 1]}"
    if dt.hour or dt.minute:
        base += f", {dt.hour:02d}:{dt.minute:02d}"
    return base


def task_bullet(task: dict[str, Any]) -> str:
    """
    Функция собирает строку буллета задачи для плана
    """
    title = task.get("title") if is_clean_title(task.get("title")) else None
    if not title:
        return ""
    parts = [title]
    deadline = format_deadline(task.get("deadline"))
    if deadline:
        parts.append(f"до {deadline}")
    priority = task.get("priority")
    if priority in {"high", "medium", "low"} and priority != "medium":
        priority_ru = {"high": "высокий приоритет", "low": "низкий приоритет"}[priority]
        parts.append(priority_ru)
    return f"- {' — '.join(parts)}"


def build_plan_fallback_message(intent: str, plan_result: dict[str, Any], tasks: list[dict[str, Any]]) -> str:
    """
    Функция собирает детерминированный текст плана дня из стейта без участия LLM
    """
    plan_result = plan_result or {}
    focus = plan_result.get("focus") if isinstance(plan_result, dict) else None
    deferred = plan_result.get("deferred") if isinstance(plan_result, dict) else None
    rationale = plan_result.get("rationale") if isinstance(plan_result, dict) else None

    def _filter_tasks(items: Any) -> list[dict[str, Any]]:
        """
        Функция оставляет только задачи с валидным title без иероглифов
        """
        out: list[dict[str, Any]] = []
        if isinstance(items, list):
            for it in items:
                if isinstance(it, dict) and is_clean_title(it.get("title")):
                    out.append(it)
        return out

    focus_items = _filter_tasks(focus)
    deferred_items = _filter_tasks(deferred)

    clean_tasks = [t for t in (tasks or []) if isinstance(t, dict) and is_clean_title(t.get("title"))]
    clean_tasks_sorted = sorted(clean_tasks, key=task_sort_key)

    if not focus_items and clean_tasks_sorted:
        if intent == "plan_week":
            focus_items = clean_tasks_sorted
        else:
            focus_items = clean_tasks_sorted[:5]
            deferred_items = deferred_items or clean_tasks_sorted[5:10]

    if intent == "plan_week":
        return format_week_plan(focus_items, plan_result.get("buckets") if isinstance(plan_result, dict) else None)

    header = "План на день:"
    lines: list[str] = [header]
    if focus_items:
        lines.append("В фокусе:")
        for it in focus_items[:6]:
            bullet = task_bullet(it)
            if bullet:
                lines.append(bullet)
    if deferred_items:
        bullets = [task_bullet(it) for it in deferred_items[:6]]
        bullets = [b for b in bullets if b]
        if bullets:
            lines.append("Можно отложить:")
            lines.extend(bullets)
    rationale_ru = [r for r in (rationale or []) if isinstance(r, str) and r.strip() and not contains_cjk(r)]
    if rationale_ru:
        lines.append("Логика: " + " ".join(rationale_ru[:3]))
    if len(lines) == 1:
        if clean_tasks_sorted:
            lines.append("В фокусе:")
            for it in clean_tasks_sorted[:5]:
                bullet = task_bullet(it)
                if bullet:
                    lines.append(bullet)
        else:
            return "На сегодня задач не нашёл. Добавьте новую через «Добавь задачу ...»."
    return "\n".join(lines)


def format_week_plan(tasks: list[dict[str, Any]], buckets: Any) -> str:
    """
    Функция группирует задачи по дням недели для плана на неделю
    """
    weekday_names = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]
    by_day: dict[int, list[dict[str, Any]]] = {}
    no_deadline: list[dict[str, Any]] = []
    for t in tasks:
        deadline_raw = t.get("deadline")
        if isinstance(deadline_raw, str) and deadline_raw.strip():
            try:
                dt = datetime.fromisoformat(deadline_raw.replace("Z", "+00:00"))
                by_day.setdefault(dt.weekday(), []).append(t)
                continue
            except Exception:
                pass
        no_deadline.append(t)

    if isinstance(buckets, dict) and buckets and not by_day:
        bucket_lines: list[str] = []
        for bname, items in buckets.items():
            if contains_cjk(str(bname)):
                continue
            titles = [it.get("title") for it in (items or []) if isinstance(it, dict) and is_clean_title(it.get("title"))]
            if not titles:
                continue
            bucket_lines.append(f"\n{bname}:")
            bucket_lines.extend(f"- {t}" for t in titles[:5])
        if bucket_lines:
            return "План на неделю:" + "".join(bucket_lines)

    if not by_day and not no_deadline:
        return "На эту неделю задач не нашёл. Добавьте новую через «Добавь задачу ...»."

    lines = ["План на неделю:"]
    for idx in range(7):
        if idx not in by_day:
            continue
        lines.append(f"\n{weekday_names[idx]}:")
        for t in sorted(by_day[idx], key=task_sort_key)[:5]:
            bullet = task_bullet(t)
            if bullet:
                lines.append(bullet)
    if no_deadline:
        lines.append("\nБез дедлайна:")
        for t in no_deadline[:5]:
            bullet = task_bullet(t)
            if bullet:
                lines.append(bullet)
    return "\n".join(lines)


def append_sources_footer(message: str, knowledge_chunks: list[dict[str, Any]]) -> str:
    """
    Функция добавляет к ответу список источников из базы знаний
    """
    if not knowledge_chunks:
        return message
    seen: list[str] = []
    for chunk in knowledge_chunks:
        src = chunk.get("source")
        if isinstance(src, str) and src and src not in seen:
            seen.append(src)
    if not seen:
        return message
    base = (message or "").rstrip()
    if "Источник" in base.split("\n")[-1]:
        return base
    label = "Источник" if len(seen) == 1 else "Источники"
    return f"{base}\n\n{label}: " + ", ".join(seen)
