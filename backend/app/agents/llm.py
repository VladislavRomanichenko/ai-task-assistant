from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.agents.formatters import contains_cjk
from app.agents.prompts import (
    CLARIFICATION_MESSAGE_SYSTEM,
    CRITIC_SYSTEM,
    DATE_TOOL_ROUTER_SYSTEM,
    HUMAN_LOOP_DECISION_SYSTEM,
    KNOWLEDGE_COMMAND_SYSTEM,
    NLU_RETRY_EXAMPLES,
    NLU_RETRY_SYSTEM,
    NLU_SYSTEM,
    NLU_USER_FORMAT_HINT,
    PLAN_RESULT_SYSTEM,
    PLANNING_COMMAND_SYSTEM,
    ROUTE_AFTER_HUMAN_LOOP_SYSTEM,
    ROUTE_AFTER_KNOWLEDGE_SYSTEM,
    ROUTE_AFTER_TASK_SYSTEM,
    TARGET_RANKER_SYSTEM,
    TASK_COMMAND_SYSTEM,
    TASK_FILTERS_SYSTEM,
)
from app.agents.state import AgentState
from app.agents.utils import safe_json_loads
from app.config import get_settings
from app.llm.interface import LLMInterface
from app.schemas.agent import (
    Intent,
    KnowledgeCommand,
    NLUExtraction,
    PlanningCommand,
    PlanningResult,
    TaskAgentCommand,
)
from app.schemas.task import TaskFilters


settings = get_settings()


async def llm_json(system_content: str, user_content: str, temperature: float = 0) -> dict[str, Any] | None:
    """
    Функция выполняет LLM запрос и парсит ответ как JSON
    """
    llm = LLMInterface()
    try:
        raw = await llm.chat_completion(
            [{"role": "system", "content": system_content}, {"role": "user", "content": user_content}],
            temperature=temperature,
        )
        parsed = safe_json_loads(raw)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        return None
    return None


async def llm_extract_nlu(
    message: str, memory_pending: bool, recent_messages: list[dict[str, str]]
) -> NLUExtraction | None:
    """
    Функция через LLM достаёт интент и сущности и возвращает NLUExtraction
    """
    llm = LLMInterface()
    prompt = {
        "role": "user",
        "content": (
            f"{NLU_USER_FORMAT_HINT}\n"
            f"memory_pending={str(memory_pending).lower()}\n"
            f"recent_messages={json.dumps(recent_messages, ensure_ascii=False)}\n"
            f"message={message}"
        ),
    }
    system = {"role": "system", "content": NLU_SYSTEM}
    try:
        raw = await llm.chat_completion([system, prompt], temperature=0)
        data = safe_json_loads(raw)
        if not isinstance(data, dict):
            return None
        return NLUExtraction.model_validate(data)
    except Exception:
        return None


async def llm_extract_nlu_retry(message: str, memory_pending: bool) -> NLUExtraction | None:
    """
    Функция повторно классифицирует запрос если первая NLU сорвалась в clarification_response
    """
    llm = LLMInterface()
    system = {"role": "system", "content": NLU_RETRY_SYSTEM}
    user = {
        "role": "user",
        "content": (
            f"memory_pending={str(memory_pending).lower()}\n"
            f"{NLU_RETRY_EXAMPLES}"
            f"message={message}"
        ),
    }
    try:
        raw = await llm.chat_completion([system, user], temperature=0)
        data = safe_json_loads(raw)
        if not isinstance(data, dict):
            return None
        return NLUExtraction.model_validate(data)
    except Exception:
        return None


async def llm_rank_target_candidates(
    message: str, target_text: str | None, candidates: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """
    Функция через LLM ранжирует подходящих кандидатов задач и выбирает одну или помечает ambiguous
    """
    if not candidates:
        return None
    data = await llm_json(
        system_content=TARGET_RANKER_SYSTEM,
        user_content=(
            f"message={message}\n"
            f"target_text={target_text or ''}\n"
            f"candidates={json.dumps(candidates[:10], ensure_ascii=False)}"
        ),
        temperature=0,
    )
    if not isinstance(data, dict):
        return None
    status = str(data.get("status") or "").strip()
    if status not in {"resolved", "ambiguous", "not_found"}:
        return None
    task_id = data.get("task_id")
    if status == "resolved":
        valid_ids = {c.get("id") for c in candidates}
        if task_id not in valid_ids:
            return {"status": "ambiguous", "task_id": None, "reason": "invalid_id"}
    return {"status": status, "task_id": task_id, "reason": data.get("reason")}


async def llm_build_task_command(
    intent: Intent,
    message: str,
    entities: dict[str, Any],
    pending_action: str | None,
    target_resolution: dict[str, Any],
    recent_tasks: list[dict[str, Any]],
    last_created_task_id: str | None,
    last_created_task_title: str | None,
) -> TaskAgentCommand | None:
    """
    Функция строит команду для TaskAgent из текста интента и контекста памяти
    """
    llm = LLMInterface()
    system = {"role": "system", "content": TASK_COMMAND_SYSTEM}
    effective_intent: Intent = intent
    if intent == "clarification_response" and pending_action in {"update_task", "delete_task", "create_task"}:
        effective_intent = pending_action
    user = {
        "role": "user",
        "content": (
            f"intent={effective_intent}\n"
            f"pending_action={pending_action}\n"
            f"entities={json.dumps(entities, ensure_ascii=False)}\n"
            f"target_resolution={json.dumps(target_resolution, ensure_ascii=False)}\n"
            f"recent_tasks={json.dumps(recent_tasks, ensure_ascii=False)}\n"
            f"last_created_task_id={last_created_task_id}\n"
            f"last_created_task_title={last_created_task_title}\n"
            f"message={message}"
        ),
    }
    try:
        raw = await llm.chat_completion([system, user], temperature=0)
        data = safe_json_loads(raw)
        if not isinstance(data, dict):
            return None
        if data.get("action") == "clarification_response":
            data["action"] = effective_intent if effective_intent in {
                "create_task",
                "list_tasks",
                "update_task",
                "delete_task",
            } else "list_tasks"
        return TaskAgentCommand.model_validate(data)
    except Exception:
        return None


async def llm_build_knowledge_command(
    message: str, entities: dict[str, Any], intent: Intent
) -> KnowledgeCommand | None:
    """
    Функция формирует поисковый запрос для KnowledgeAgent через LLM
    """
    data = await llm_json(
        system_content=KNOWLEDGE_COMMAND_SYSTEM,
        user_content=(
            f"intent={intent}\n"
            f"entities={json.dumps(entities, ensure_ascii=False)}\n"
            f"message={message}"
        ),
        temperature=0,
    )
    if not isinstance(data, dict):
        return None
    query = str(data.get("query") or message or "").strip()
    if not query:
        return None
    methodology = data.get("methodology")
    top_k_value = data.get("top_k")
    try:
        top_k = int(top_k_value) if top_k_value is not None else 5
    except Exception:
        top_k = 5
    top_k = max(1, min(10, top_k))
    filters_value = data.get("filters") if isinstance(data.get("filters"), dict) else {}
    try:
        return KnowledgeCommand(query=query, methodology=methodology, top_k=top_k, filters=filters_value)
    except Exception:
        return None


async def llm_build_planning_command(
    intent: Intent, message: str, entities: dict[str, Any], default_hours: int
) -> PlanningCommand | None:
    """
    Функция строит PlanningCommand на основе интента сущностей и предпочтений пользователя
    """
    data = await llm_json(
        system_content=PLANNING_COMMAND_SYSTEM,
        user_content=(
            f"intent={intent}\n"
            f"default_hours={default_hours}\n"
            f"entities={json.dumps(entities, ensure_ascii=False)}\n"
            f"message={message}"
        ),
        temperature=0,
    )
    if not isinstance(data, dict):
        return None
    try:
        return PlanningCommand.model_validate(data)
    except Exception:
        return None


async def llm_plan_result(
    intent: Intent, message: str, command: PlanningCommand, tasks: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """
    Функция через LLM раскладывает задачи на focus deferred и формирует rationale
    """
    tasks_short = [
        {
            "id": t.get("id"),
            "title": t.get("title"),
            "deadline": t.get("deadline"),
            "priority": t.get("priority"),
            "status": t.get("status"),
        }
        for t in tasks[:24]
    ]
    data = await llm_json(
        system_content=PLAN_RESULT_SYSTEM,
        user_content=(
            f"intent={intent}\n"
            f"command={command.model_dump_json()}\n"
            f"message={message}\n"
            f"tasks={json.dumps(tasks_short, ensure_ascii=False)}"
        ),
        temperature=0.2,
    )
    if isinstance(data, dict) and data.get("mode") in {"day", "week", "methodology"}:
        try:
            PlanningResult.model_validate(data)
            return data
        except Exception:
            return data
    return None


async def llm_select_date_tool_call(message: str) -> dict[str, Any] | None:
    """
    Функция решает нужно ли вызывать date tool для текущего сообщения
    """
    data = await llm_json(
        system_content=DATE_TOOL_ROUTER_SYSTEM,
        user_content=f"message={message}",
        temperature=0,
    )
    if not isinstance(data, dict):
        return None
    if not isinstance(data.get("use_date_tool"), bool):
        return None
    return data


async def llm_build_task_filters(
    raw_filters: dict[str, Any], timeframe: Any, message: str, date_parse: dict[str, Any]
) -> TaskFilters:
    """
    Функция нормализует фильтры задач через LLM с учётом таймзоны и now
    """
    now = datetime.now(ZoneInfo(settings.tz))
    data = await llm_json(
        system_content=TASK_FILTERS_SYSTEM,
        user_content=(
            f"timezone={settings.tz}\n"
            f"now_iso={now.isoformat()}\n"
            f"message={message}\n"
            f"timeframe={timeframe}\n"
            f"date_parse={json.dumps(date_parse, ensure_ascii=False, default=str)}\n"
            f"raw_filters={json.dumps(raw_filters, ensure_ascii=False)}"
        ),
        temperature=0,
    )
    if isinstance(data, dict):
        cleaned = {k: v for k, v in data.items() if v is not None}
        for date_key in ("dateFrom", "dateTo"):
            value = cleaned.get(date_key)
            if isinstance(value, str):
                try:
                    datetime.fromisoformat(value.replace("Z", "+00:00"))
                except Exception:
                    cleaned.pop(date_key, None)
        try:
            return TaskFilters(**cleaned)
        except Exception:
            pass
    return TaskFilters()


async def llm_critic_validate(state: AgentState) -> dict[str, Any]:
    """
    Функция запускает LLM критика как запасной слой проверки результата
    """
    intent = state.get("intent")
    knowledge_len = len(state.get("knowledge_result", []) or [])
    if intent in {"productivity_advice", "apply_methodology"} and knowledge_len > 0:
        return {"status": "ok", "message": ""}
    task_command = state.get("task_command") or {}
    patch = task_command.get("patch") if isinstance(task_command, dict) else None
    patch_keys = [k for k, v in (patch or {}).items() if v is not None] if isinstance(patch, dict) else []
    plan_result = state.get("plan_result") or {}
    rationale_text = " ".join(
        str(item) for item in (plan_result.get("rationale") or []) if isinstance(item, str)
    ) if isinstance(plan_result, dict) else ""
    plan_has_cjk = contains_cjk(rationale_text) or contains_cjk(json.dumps(plan_result, ensure_ascii=False))
    compact_state = {
        "intent": intent,
        "nlu_confidence": state.get("nlu_confidence"),
        "task_command_action": task_command.get("action") if isinstance(task_command, dict) else None,
        "task_command_task_id": task_command.get("task_id") if isinstance(task_command, dict) else None,
        "task_command_patch_keys": patch_keys,
        "task_result": state.get("task_result", {}),
        "tasks_len": len(state.get("tasks", []) or []),
        "target_resolution": state.get("target_resolution", {}),
        "date_parse": state.get("date_parse", {}),
        "knowledge_result_len": knowledge_len,
        "plan_has_non_russian_chars": plan_has_cjk,
        "needs_clarification": bool(state.get("needs_clarification")),
    }
    data = await llm_json(
        system_content=CRITIC_SYSTEM,
        user_content=f"state={json.dumps(compact_state, ensure_ascii=False, default=str)}",
        temperature=0,
    )
    if isinstance(data, dict):
        status = str(data.get("status", "ok"))
        message = str(data.get("message", "") or "")
        if status in {"ok", "needs_clarification", "not_found", "knowledge_without_context", "invalid_response"}:
            return {"status": status, "message": message}
    task_result = state.get("task_result", {})
    if task_result.get("status") == "ambiguous":
        return {"status": "needs_clarification", "message": "Нужно уточнение."}
    if task_result.get("status") == "not_found":
        return {"status": "not_found", "message": "Задача не найдена."}
    return {"status": "ok", "message": ""}


async def llm_build_clarification_message(
    user_message: str, pending_action: str | None, candidates: list[dict[str, Any]]
) -> str:
    """
    Функция формулирует уточняющий вопрос пользователю через LLM
    """
    data = await llm_json(
        system_content=CLARIFICATION_MESSAGE_SYSTEM,
        user_content=(
            f"user_message={user_message}\n"
            f"pending_action={pending_action}\n"
            f"candidates={json.dumps(candidates[:7], ensure_ascii=False)}"
        ),
        temperature=0.2,
    )
    if isinstance(data, dict):
        message = str(data.get("message") or "").strip()
        if message:
            return message
    if candidates:
        choices = [f"{idx + 1}. {item.get('title', 'Без названия')}" for idx, item in enumerate(candidates[:7])]
        return "Уточните, какую задачу выбрать:\n" + "\n".join(choices)
    return "Нужно уточнение перед выполнением действия."


async def llm_human_loop_decision(state: AgentState, critic: dict[str, Any], task_result: dict[str, Any]) -> bool:
    """
    Функция через LLM решает нужно ли уточнение перед ответом
    """
    data = await llm_json(
        system_content=HUMAN_LOOP_DECISION_SYSTEM,
        user_content=(
            f"state_needs_clarification={bool(state.get('needs_clarification'))}\n"
            f"critic={json.dumps(critic, ensure_ascii=False)}\n"
            f"task_result={json.dumps(task_result, ensure_ascii=False, default=str)}"
        ),
        temperature=0,
    )
    if isinstance(data, dict) and isinstance(data.get("needs_clarification"), bool):
        return data["needs_clarification"]
    return (
        bool(state.get("needs_clarification"))
        or critic.get("status") == "needs_clarification"
        or task_result.get("status") == "ambiguous"
    )


async def llm_route_after_task(intent: Intent, task_result: dict[str, Any]) -> str:
    """
    Функция через LLM выбирает следующий узел графа после TaskAgent
    """
    data = await llm_json(
        system_content=ROUTE_AFTER_TASK_SYSTEM,
        user_content=f"intent={intent}\ntask_result={json.dumps(task_result, ensure_ascii=False, default=str)}",
        temperature=0,
    )
    if isinstance(data, dict) and data.get("next") in {"planning", "critic", "both"}:
        return str(data["next"])
    if intent == "apply_methodology":
        return "both"
    if intent in {"plan_day", "plan_week"}:
        return "planning"
    return "critic"


async def llm_route_after_knowledge(intent: Intent, knowledge_result: list[dict[str, Any]]) -> str:
    """
    Функция через LLM выбирает следующий узел графа после KnowledgeAgent
    """
    data = await llm_json(
        system_content=ROUTE_AFTER_KNOWLEDGE_SYSTEM,
        user_content=f"intent={intent}\nknowledge_len={len(knowledge_result)}",
        temperature=0,
    )
    if isinstance(data, dict) and data.get("next") in {"planning", "critic"}:
        return str(data["next"])
    if intent == "apply_methodology" and knowledge_result:
        return "planning"
    return "critic"


async def llm_route_after_human_loop(needs_clarification: bool) -> str:
    """
    Функция через LLM выбирает следующий узел графа после human loop
    """
    data = await llm_json(
        system_content=ROUTE_AFTER_HUMAN_LOOP_SYSTEM,
        user_content=f"needs_clarification={str(needs_clarification).lower()}",
        temperature=0,
    )
    if isinstance(data, dict) and data.get("next") in {"memory", "response"}:
        return str(data["next"])
    return "memory" if needs_clarification else "response"
