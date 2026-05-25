from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

from langchain_core.messages import AIMessage
from langgraph.prebuilt import ToolNode

from app.agents.formatters import contains_cjk
from app.agents.state import AgentState


def safe_json_loads(text: str) -> Any:
    """
    Функция аккуратно вытаскивает JSON из ответа LLM убирая markdown обёртки
    """
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        cleaned = cleaned.replace("json", "", 1).strip()
    try:
        return json.loads(cleaned)
    except Exception:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise


def sanitize_patch(patch: dict[str, Any]) -> dict[str, Any]:
    """
    Функция чистит patch от запрещённых значений и пустых ключей
    """
    allowed = {"title", "deadline", "priority", "tag", "status"}
    cleaned: dict[str, Any] = {}
    for key, value in patch.items():
        if key not in allowed or value is None:
            continue
        if isinstance(value, str):
            value = value.strip()
            if not value:
                continue
        cleaned[key] = value
    deadline = cleaned.get("deadline")
    if isinstance(deadline, str):
        normalized = deadline.replace("Z", "+00:00")
        try:
            datetime.fromisoformat(normalized)
        except Exception:
            cleaned.pop("deadline", None)
    return cleaned


def message_has_date_hint(message: str) -> bool:
    """
    Функция грубо проверяет есть ли в сообщении намёк на дату или относительный срок
    """
    if not message:
        return False
    lower = message.lower()
    tokens = [
        "сегодня",
        "завтра",
        "послезавтра",
        "через",
        "вечер",
        "утро",
        "ночь",
        "час",
        "минут",
        "понедельник",
        "вторник",
        "сред",
        "четверг",
        "пятниц",
        "суббот",
        "воскресен",
        "неделю",
    ]
    return any(token in lower for token in tokens)


def task_to_dict(task: Any) -> dict[str, Any]:
    """
    Функция превращает ORM объект задачи в обычный dict
    """
    return {
        "id": task.id,
        "title": task.title,
        "deadline": task.deadline,
        "priority": task.priority,
        "tag": task.tag,
        "status": task.status,
        "createdAt": task.created_at.isoformat() if task.created_at else None,
        "updatedAt": task.updated_at.isoformat() if task.updated_at else None,
    }


async def invoke_tool_node(tool_node: ToolNode, tool_name: str, args: dict[str, Any]) -> Any:
    """
    Функция вызывает LangGraph ToolNode и достаёт payload результата
    """
    result = await tool_node.ainvoke(
        {
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[{"name": tool_name, "args": args, "id": f"{tool_name}_call", "type": "tool_call"}],
                )
            ]
        }
    )
    messages = result.get("messages", [])
    if not messages:
        return None
    content = messages[-1].content
    if isinstance(content, list):
        text = "".join(part.get("text", "") for part in content if isinstance(part, dict))
        return safe_json_loads(text) if text else None
    if isinstance(content, str):
        try:
            return safe_json_loads(content)
        except Exception:
            return content
    return content


def deterministic_critic_check(state: AgentState) -> dict[str, Any] | None:
    """
    Функция ловит мусор и пропуски в результатах агентов без LLM по детерминированным правилам
    """
    intent = state.get("intent")
    plan_result = state.get("plan_result") or {}
    task_result = state.get("task_result") or {}

    bad_fields: list[str] = []

    def _flatten_titles(items: Any) -> list[str]:
        """
        Функция собирает плоский список title из списка задач
        """
        out: list[str] = []
        if isinstance(items, list):
            for it in items:
                if isinstance(it, dict):
                    t = it.get("title")
                    if isinstance(t, str):
                        out.append(t)
        return out

    for key in ("focus", "deferred"):
        titles = _flatten_titles(plan_result.get(key)) if isinstance(plan_result, dict) else []
        if any(contains_cjk(t) for t in titles):
            bad_fields.append(f"plan_result.{key}")

    buckets = plan_result.get("buckets") if isinstance(plan_result, dict) else None
    if isinstance(buckets, dict):
        for bname, items in buckets.items():
            if contains_cjk(str(bname)) or any(contains_cjk(t) for t in _flatten_titles(items)):
                bad_fields.append(f"plan_result.buckets.{bname}")
                break

    task_msg = task_result.get("message") if isinstance(task_result, dict) else None
    if isinstance(task_msg, str) and contains_cjk(task_msg):
        bad_fields.append("task_result.message")

    if bad_fields:
        return {
            "status": "invalid_response",
            "message": "Обнаружены не-русские символы в ответе агента: " + ", ".join(bad_fields),
            "bad_fields": bad_fields,
        }

    task_command = state.get("task_command") or {}
    if isinstance(task_command, dict):
        action = task_command.get("action")
        if action in {"update_task", "delete_task"} and not task_command.get("task_id") and not state.get("needs_clarification"):
            return {
                "status": "needs_clarification",
                "message": "Не удалось определить, к какой задаче применить действие.",
            }
        if action == "update_task":
            patch = task_command.get("patch") or {}
            if isinstance(patch, dict) and not any(v is not None for v in patch.values()):
                return {
                    "status": "needs_clarification",
                    "message": "Уточните, что именно изменить в задаче.",
                }

    nlu_confidence = state.get("nlu_confidence")
    if isinstance(nlu_confidence, (int, float)) and nlu_confidence < 0.5 and intent != "unknown":
        return {
            "status": "needs_clarification",
            "message": "Не до конца понял запрос. Уточните, пожалуйста.",
        }

    return None
