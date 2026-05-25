from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from langgraph.prebuilt import ToolNode
from sqlalchemy.orm import Session

from app.agents.formatters import (
    append_sources_footer,
    build_plan_fallback_message,
    contains_cjk,
)
from app.agents.llm import (
    llm_build_clarification_message,
    llm_build_knowledge_command,
    llm_build_planning_command,
    llm_build_task_command,
    llm_build_task_filters,
    llm_critic_validate,
    llm_extract_nlu,
    llm_extract_nlu_retry,
    llm_human_loop_decision,
    llm_plan_result,
    llm_rank_target_candidates,
    llm_route_after_human_loop,
    llm_route_after_knowledge,
    llm_route_after_task,
    llm_select_date_tool_call,
)
from app.agents.prompts import CALENDAR_ANSWER_SYSTEM, RESPONSE_BUILDER_SYSTEM
from app.agents.state import AgentState, validated_update
from app.agents.tools import retrieve_knowledge_tool, search_tasks_tool
from app.agents.utils import (
    deterministic_critic_check,
    invoke_tool_node,
    message_has_date_hint,
    safe_json_loads,
    sanitize_patch,
    task_to_dict,
)
from app.config import get_settings
from app.llm.interface import LLMInterface
from app.schemas.agent import (
    DateParseResult,
    FinalResponse,
    Intent,
    KnowledgeCommand,
    PlanningCommand,
    TargetResolutionResult,
    TaskAgentResult,
    TaskCandidate,
)
from app.schemas.task import TaskCreate, TaskFilters, TaskPatch
from app.services.date_parser import normalize_datetime_tool
from app.services.memory_service import MemoryService
from app.services.planning_service import PlanningService
from app.services.task_service import TaskService


settings = get_settings()


DATE_TOOL_NODE = ToolNode([normalize_datetime_tool])
KNOWLEDGE_TOOL_NODE = ToolNode([retrieve_knowledge_tool])
SEARCH_TASKS_TOOL_NODE = ToolNode([search_tasks_tool])


async def orchestrator_node(state: AgentState) -> AgentState:
    """
    Функция запускает NLU и определяет интент и сущности из сообщения пользователя
    """
    memory = MemoryService.get_short_term(state["session_id"])
    memory_pending = memory.pending_clarification is not None
    nlu = await llm_extract_nlu(
        message=state["user_message"],
        memory_pending=memory_pending,
        recent_messages=memory.recent_messages[-6:],
    )
    if nlu is None or nlu.intent == "unknown":
        retry_nlu = await llm_extract_nlu_retry(state["user_message"], memory_pending)
        if retry_nlu is not None:
            nlu = retry_nlu

    fallback_intent: Intent = "clarification_response" if memory_pending else "unknown"
    intent: Intent = nlu.intent if nlu else fallback_intent
    entities_model = nlu.entities if nlu else None
    entities = entities_model.model_dump() if entities_model else {}
    llm_route = nlu.route if nlu else None
    nlu_needs_clarification = nlu.needs_clarification if nlu else False
    nlu_confidence = nlu.confidence if nlu else None
    nlu_payload = nlu.model_dump() if nlu else {}

    direct_action_intents = {
        "create_task",
        "list_tasks",
        "update_task",
        "delete_task",
        "plan_day",
        "plan_week",
        "apply_methodology",
        "productivity_advice",
    }
    if intent in direct_action_intents and not memory_pending and llm_route in {"task", "planning", "knowledge"}:
        nlu_needs_clarification = False

    if memory_pending and intent in {"productivity_advice", "apply_methodology", "plan_day", "plan_week", "list_tasks"}:
        MemoryService.clear_pending_clarification(memory)
        memory_pending = False

    if intent == "clarification_response" and not memory_pending:
        retry = await llm_extract_nlu_retry(state["user_message"], memory_pending=False)
        if retry is not None and retry.intent != "clarification_response":
            intent = retry.intent
            entities = retry.entities.model_dump()
            llm_route = retry.route
            nlu_confidence = retry.confidence
            nlu_needs_clarification = retry.needs_clarification
            nlu_payload = retry.model_dump()

    memory.last_intent = intent
    memory.recent_messages.append({"role": "user", "content": state["user_message"]})
    MemoryService.save_short_term(memory)

    return validated_update(
        state,
        {
            "nlu": nlu_payload,
            "intent": intent,
            "entities": entities,
            "route": llm_route,
            "nlu_confidence": nlu_confidence,
            "context_updated": True,
            "status": "success",
            "needs_clarification": nlu_needs_clarification,
            "pending_action": None,
            "candidates": [],
            "sources": [],
        },
    )


async def date_parser_node(state: AgentState) -> AgentState:
    """
    Функция вызывает date tool и нормализует относительную дату в конкретный datetime
    """
    entities = state.get("entities", {}) or {}
    intent: Intent = state.get("intent", "unknown")
    message = state.get("user_message", "")
    phrase = entities.get("date_phrase") or entities.get("deadline")
    needs_for_create = intent == "create_task" and (phrase or message_has_date_hint(message))
    needs_for_update = intent in {"update_task", "clarification_response"} and (
        phrase or entities.get("timeframe")
    )
    needs_for_list = intent == "list_tasks" and (phrase or entities.get("timeframe"))
    if not (needs_for_create or needs_for_update or needs_for_list):
        return validated_update(state, {"date_parse": DateParseResult().model_dump(), "date_resolution": {}})

    tool_text = phrase or entities.get("timeframe") or message
    payload = await invoke_tool_node(
        DATE_TOOL_NODE,
        "normalize_datetime_tool",
        {"text": tool_text, "timezone": settings.tz},
    )
    if not isinstance(payload, dict):
        return validated_update(state, {"date_parse": DateParseResult(input=tool_text).model_dump(), "date_resolution": {}})

    resolved_raw = payload.get("resolvedDateTime")
    resolved: str | None = None
    if isinstance(resolved_raw, str) and resolved_raw.strip():
        try:
            datetime.fromisoformat(resolved_raw.replace("Z", "+00:00"))
            resolved = resolved_raw
        except Exception:
            resolved = None
    needs_clar = bool(payload.get("needsClarification")) or (resolved_raw is not None and resolved is None)
    granularity = "datetime" if resolved else "unknown"
    confidence_map = {"high": 0.9, "medium": 0.6, "low": 0.3}
    confidence_value = confidence_map.get(str(payload.get("confidence", "")).lower(), 0.0)
    result = DateParseResult(
        input=tool_text,
        resolved_datetime=resolved,
        granularity=granularity,
        confidence=confidence_value,
        needs_clarification=needs_clar,
    )
    return validated_update(
        state,
        {"date_parse": result.model_dump(), "date_resolution": payload},
    )


async def target_resolver_node(state: AgentState) -> AgentState:
    """
    Функция находит идентификатор задачи по тексту или позиции из контекста диалога
    """
    intent: Intent = state.get("intent", "unknown")
    if intent not in {"update_task", "delete_task", "clarification_response"}:
        return validated_update(
            state,
            {"target_resolution": TargetResolutionResult(status="skipped").model_dump()},
        )

    memory = MemoryService.get_short_term(state["session_id"])
    entities = state.get("entities", {}) or {}
    message = state.get("user_message", "")
    target_text = entities.get("target_text") or entities.get("title")
    target_position = entities.get("target_position")

    if target_position and isinstance(target_position, int) and target_position > 0:
        for item in memory.last_shown_tasks:
            if item.get("position") == target_position:
                return validated_update(
                    state,
                    {
                        "target_resolution": TargetResolutionResult(
                            status="resolved", task_id=item.get("taskId")
                        ).model_dump()
                    },
                )
        if memory.pending_clarification and len(memory.pending_clarification.candidates) >= target_position:
            candidate = memory.pending_clarification.candidates[target_position - 1]
            return validated_update(
                state,
                {
                    "target_resolution": TargetResolutionResult(
                        status="resolved", task_id=candidate.id
                    ).model_dump()
                },
            )

    candidates: list[dict[str, Any]] = []
    if memory.pending_clarification and memory.pending_clarification.candidates:
        candidates = [c.model_dump() for c in memory.pending_clarification.candidates]

    if not candidates and target_text:
        payload = await invoke_tool_node(
            SEARCH_TASKS_TOOL_NODE,
            "search_tasks_tool",
            {"query": target_text},
        )
        if isinstance(payload, dict):
            payload_candidates = payload.get("candidates")
            if isinstance(payload_candidates, list):
                candidates = [c for c in payload_candidates if isinstance(c, dict)]

    if not candidates and not target_text:
        if memory.last_created_task_id:
            return validated_update(
                state,
                {
                    "target_resolution": TargetResolutionResult(
                        status="resolved", task_id=memory.last_created_task_id
                    ).model_dump()
                },
            )
        return validated_update(
            state,
            {"target_resolution": TargetResolutionResult(status="not_found").model_dump()},
        )

    if not candidates:
        return validated_update(
            state,
            {"target_resolution": TargetResolutionResult(status="not_found").model_dump()},
        )

    if len(candidates) == 1:
        return validated_update(
            state,
            {
                "target_resolution": TargetResolutionResult(
                    status="resolved", task_id=candidates[0].get("id")
                ).model_dump()
            },
        )

    ranked = await llm_rank_target_candidates(message, target_text, candidates)
    if ranked is not None:
        if ranked.get("status") == "resolved" and ranked.get("task_id"):
            return validated_update(
                state,
                {
                    "target_resolution": TargetResolutionResult(
                        status="resolved", task_id=ranked["task_id"]
                    ).model_dump()
                },
            )
        if ranked.get("status") == "ambiguous":
            return validated_update(
                state,
                {
                    "target_resolution": TargetResolutionResult(
                        status="ambiguous",
                        candidates=[TaskCandidate(**c) for c in candidates],
                    ).model_dump()
                },
            )
    return validated_update(
        state,
        {
            "target_resolution": TargetResolutionResult(
                status="ambiguous",
                candidates=[TaskCandidate(**c) for c in candidates],
            ).model_dump()
        },
    )


async def task_agent_node(state: AgentState) -> AgentState:
    """
    Функция выполняет CRUD над задачами по сгенерированной LLM команде
    """
    db: Session = state["db"]
    service = TaskService(db)
    memory = MemoryService.get_short_term(state["session_id"])
    message = state["user_message"]
    intent: Intent = state.get("intent", "unknown")
    entities = state.get("entities", {}) or {}
    date_parse = state.get("date_parse", {}) or {}
    target_resolution = state.get("target_resolution", {}) or {}

    if intent not in {"create_task", "list_tasks", "update_task", "delete_task", "clarification_response"}:
        return await _task_update(state, {"task_result": TaskAgentResult(status="skipped").model_dump()})

    command = await llm_build_task_command(
        intent=intent,
        message=message,
        entities=entities,
        pending_action=state.get("pending_action"),
        target_resolution=target_resolution,
        recent_tasks=memory.last_shown_tasks[-10:],
        last_created_task_id=memory.last_created_task_id,
        last_created_task_title=memory.last_created_task_title,
    )
    command_payload = command.model_dump() if command else {}

    effective_action = command.action if command else (
        intent if intent in {"create_task", "list_tasks", "update_task", "delete_task"} else "list_tasks"
    )

    if intent == "clarification_response" and memory.pending_clarification is not None:
        effective_action = memory.pending_clarification.action

    if effective_action == "create_task":
        title = (command.title if command else None) or entities.get("title") or "Новая задача"
        resolved_dt = date_parse.get("resolved_datetime")
        if (date_parse.get("needs_clarification") and not resolved_dt) and (
            entities.get("date_phrase") or message_has_date_hint(message)
        ):
            MemoryService.set_pending_clarification(
                memory=memory,
                action="create_task",
                reason="ambiguous_date",
                original_message=message,
                candidates=[],
            )
            MemoryService.save_short_term(memory)
            return await _task_update(
                state,
                {
                    "task_command": command_payload,
                    "task_result": TaskAgentResult(status="ambiguous", action="create").model_dump(),
                    "needs_clarification": True,
                    "pending_action": "clarify_date_for_create",
                },
            )

        priority = (command.priority if command else None) or entities.get("priority") or "medium"
        tag = (command.tag if command else None) or entities.get("tag")
        payload = TaskCreate(title=title, deadline=resolved_dt, priority=priority, tag=tag)
        task = service.create(payload)
        memory.last_created_task_id = task.id
        memory.last_created_task_title = task.title
        MemoryService.save_short_term(memory)
        return await _task_update(
            state,
            {
                "task_command": command_payload,
                "task_result": TaskAgentResult(status="success", action="create", task=task_to_dict(task)).model_dump(),
                "tasks": [task_to_dict(task)],
                "needs_clarification": False,
                "pending_action": None,
                "candidates": [],
            },
        )

    if effective_action == "list_tasks":
        raw_filters = (command.filters if command and isinstance(command.filters, dict) else {}) or {}
        filters = await llm_build_task_filters(
            raw_filters,
            entities.get("timeframe"),
            message,
            date_parse,
        )
        tasks = service.list(filters)
        task_dicts = [task_to_dict(t) for t in tasks]
        memory.last_shown_tasks = [
            {"position": idx + 1, "taskId": t["id"], "title": t["title"]} for idx, t in enumerate(task_dicts)
        ]
        memory.last_filters = filters.model_dump(exclude_none=True)
        MemoryService.save_short_term(memory)
        return await _task_update(
            state,
            {
                "task_command": command_payload,
                "task_result": TaskAgentResult(status="success", action="list").model_dump(),
                "tasks": task_dicts,
                "needs_clarification": False,
                "pending_action": None,
                "candidates": [],
            },
        )

    if effective_action in {"update_task", "delete_task"}:
        target_status = target_resolution.get("status")
        target_id = (command.task_id if command else None) or target_resolution.get("task_id")

        if target_status == "ambiguous" or (not target_id and target_resolution.get("candidates")):
            candidates_raw = target_resolution.get("candidates") or []
            candidates = [c for c in candidates_raw if isinstance(c, dict)]
            MemoryService.set_pending_clarification(
                memory=memory,
                action=effective_action,
                reason="multiple_candidates",
                original_message=message,
                candidates=candidates,
            )
            MemoryService.save_short_term(memory)
            return await _task_update(
                state,
                {
                    "task_command": command_payload,
                    "task_result": TaskAgentResult(
                        status="ambiguous",
                        action=effective_action,
                        candidates=[TaskCandidate(**c) for c in candidates],
                    ).model_dump(),
                    "needs_clarification": True,
                    "pending_action": effective_action,
                    "candidates": candidates,
                },
            )

        if not target_id:
            return await _task_update(
                state,
                {
                    "task_command": command_payload,
                    "task_result": TaskAgentResult(status="not_found", action=effective_action).model_dump(),
                },
            )

        if effective_action == "delete_task":
            deleted = service.delete(target_id)
            if not deleted:
                return await _task_update(
                    state,
                    {
                        "task_command": command_payload,
                        "task_result": TaskAgentResult(status="not_found", action="delete_task").model_dump(),
                    },
                )
            MemoryService.clear_pending_clarification(memory)
            MemoryService.save_short_term(memory)
            return await _task_update(
                state,
                {
                    "task_command": command_payload,
                    "task_result": TaskAgentResult(
                        status="success", action="delete", task_id=target_id
                    ).model_dump(),
                    "needs_clarification": False,
                    "pending_action": None,
                    "candidates": [],
                },
            )

        patch_dict: dict[str, Any] = {}
        if command and command.patch is not None:
            patch_dict.update({k: v for k, v in command.patch.model_dump().items() if v is not None})
        if command and command.priority and "priority" not in patch_dict:
            patch_dict["priority"] = command.priority
        if command and command.status and "status" not in patch_dict:
            patch_dict["status"] = command.status
        if command and command.tag and "tag" not in patch_dict:
            patch_dict["tag"] = command.tag
        if command and command.title and "title" not in patch_dict:
            patch_dict["title"] = command.title

        resolved_dt = date_parse.get("resolved_datetime")
        if resolved_dt and "deadline" not in patch_dict:
            patch_dict["deadline"] = resolved_dt
        if date_parse.get("needs_clarification") and not resolved_dt and (
            entities.get("date_phrase") and "deadline" not in patch_dict
        ):
            MemoryService.set_pending_clarification(
                memory=memory,
                action="update_task",
                reason="ambiguous_date",
                original_message=message,
                candidates=[],
            )
            MemoryService.save_short_term(memory)
            return await _task_update(
                state,
                {
                    "task_command": command_payload,
                    "task_result": TaskAgentResult(status="ambiguous", action="update_task").model_dump(),
                    "needs_clarification": True,
                    "pending_action": "clarify_date_for_update",
                },
            )

        patch_dict = sanitize_patch(patch_dict)
        if not patch_dict:
            return await _task_update(
                state,
                {
                    "task_command": command_payload,
                    "task_result": TaskAgentResult(status="skipped", action="update_task", reason="empty_patch").model_dump(),
                },
            )

        try:
            patch = TaskPatch(**patch_dict)
        except Exception:
            return await _task_update(
                state,
                {
                    "task_command": command_payload,
                    "task_result": TaskAgentResult(status="error", action="update_task", reason="invalid_patch").model_dump(),
                },
            )
        updated = service.update(target_id, patch)
        if not updated:
            return await _task_update(
                state,
                {
                    "task_command": command_payload,
                    "task_result": TaskAgentResult(status="not_found", action="update_task").model_dump(),
                },
            )
        MemoryService.clear_pending_clarification(memory)
        MemoryService.save_short_term(memory)
        updated_task = task_to_dict(updated)
        return await _task_update(
            state,
            {
                "task_command": command_payload,
                "task_result": TaskAgentResult(status="success", action="update", task=updated_task).model_dump(),
                "tasks": [updated_task],
                "needs_clarification": False,
                "pending_action": None,
                "candidates": [],
            },
        )

    return await _task_update(state, {"task_result": TaskAgentResult(status="skipped").model_dump()})


async def knowledge_agent_node(state: AgentState) -> AgentState:
    """
    Функция запускает RAG поиск по локальной базе знаний и собирает чанки и источники
    """
    intent: Intent = state.get("intent", "unknown")
    if intent not in {"productivity_advice", "apply_methodology"}:
        return validated_update(state, {"knowledge_command": {}, "knowledge_result": [], "sources": [], "post_knowledge_route": "critic"})

    memory = MemoryService.get_short_term(state["session_id"])
    if memory.pending_clarification is not None:
        MemoryService.clear_pending_clarification(memory)
        MemoryService.save_short_term(memory)

    command = await llm_build_knowledge_command(
        message=state.get("user_message", ""),
        entities=state.get("entities", {}) or {},
        intent=intent,
    )
    if command is None:
        command = KnowledgeCommand(query=state.get("user_message", ""), top_k=5)

    payload = await invoke_tool_node(
        KNOWLEDGE_TOOL_NODE,
        "retrieve_knowledge_tool",
        {"query": command.query, "top_k": command.top_k},
    )
    if not isinstance(payload, dict):
        next_route = await llm_route_after_knowledge(intent, [])
        return validated_update(
            state,
            {
                "knowledge_command": command.model_dump(),
                "knowledge_result": [],
                "sources": [],
                "post_knowledge_route": next_route,
            },
        )
    chunks = payload.get("chunks", [])
    next_route = await llm_route_after_knowledge(intent, chunks if isinstance(chunks, list) else [])
    return validated_update(
        state,
        {
            "knowledge_command": command.model_dump(),
            "knowledge_result": chunks if isinstance(chunks, list) else [],
            "sources": payload.get("sources", []),
            "post_knowledge_route": next_route,
        },
    )


async def planning_agent_node(state: AgentState) -> AgentState:
    """
    Функция собирает план дня недели или применяет методологию к задачам
    """
    intent: Intent = state.get("intent", "unknown")
    if intent not in {"plan_day", "plan_week", "apply_methodology"}:
        return validated_update(state, {"planning_command": {}, "plan_result": {}})

    tasks = state.get("tasks", []) or []
    if not tasks and state.get("db") is not None:
        tasks = [task_to_dict(t) for t in TaskService(state["db"]).list(TaskFilters(status="not_done"))]

    long_term = MemoryService.get_long_term(state["db"], state["user_id"]) if state.get("db") is not None else {}
    default_hours = long_term.get("planningPreferences", {}).get("maxFocusBlocksPerDay", 6) if isinstance(long_term, dict) else 6

    command = await llm_build_planning_command(
        intent=intent,
        message=state.get("user_message", ""),
        entities=state.get("entities", {}) or {},
        default_hours=default_hours,
    )
    if command is None:
        mode = "week" if intent == "plan_week" else ("methodology" if intent == "apply_methodology" else "day")
        command = PlanningCommand(
            mode=mode,
            available_hours=default_hours,
            methodology=(state.get("entities", {}) or {}).get("methodology"),
        )

    if intent == "plan_week":
        plan = PlanningService.plan_week(tasks)
        return validated_update(state, {"planning_command": command.model_dump(), "plan_result": plan, "tasks": tasks})

    if intent == "apply_methodology":
        methodology = command.methodology or (state.get("entities", {}) or {}).get("methodology") or "eisenhower_matrix"
        plan = PlanningService.apply_methodology(methodology, tasks)
        return validated_update(state, {"planning_command": command.model_dump(), "plan_result": plan, "tasks": tasks})

    llm_plan = await llm_plan_result(
        intent=intent,
        message=state.get("user_message", ""),
        command=command,
        tasks=tasks,
    )
    if isinstance(llm_plan, dict) and llm_plan:
        return validated_update(state, {"planning_command": command.model_dump(), "plan_result": llm_plan, "tasks": tasks})

    hours = command.available_hours or default_hours
    plan = PlanningService.plan_day(tasks, available_hours=hours)
    return validated_update(state, {"planning_command": command.model_dump(), "plan_result": plan, "tasks": tasks})


async def critic_agent_node(state: AgentState) -> AgentState:
    """
    Функция запускает проверку результата перед ответом пользователю
    """
    deterministic = deterministic_critic_check(state)
    if deterministic is not None:
        return validated_update(state, {"critic_result": deterministic})
    critic = await llm_critic_validate(state)
    return validated_update(state, {"critic_result": critic})


async def human_in_the_loop_node(state: AgentState) -> AgentState:
    """
    Функция решает нужно ли спросить уточнение у пользователя или идти к ответу
    """
    critic = state.get("critic_result", {})
    task_result = state.get("task_result", {})
    intent: Intent = state.get("intent", "unknown")
    knowledge_chunks = state.get("knowledge_result", []) or []

    if intent in {"productivity_advice", "apply_methodology"} and knowledge_chunks:
        return validated_update(
            state,
            {
                "graph_trace": [{"node": "human_loop", "needs_clarification": False, "reason": "knowledge_has_context"}],
                "post_human_route": "response",
                "needs_clarification": False,
                "status": "success",
            },
        )

    if critic.get("status") == "invalid_response":
        return validated_update(
            state,
            {
                "graph_trace": [{"node": "human_loop", "needs_clarification": False, "reason": "invalid_response"}],
                "post_human_route": "response",
                "needs_clarification": False,
            },
        )

    needs_clarification = await llm_human_loop_decision(state, critic, task_result)
    next_route = await llm_route_after_human_loop(needs_clarification)
    if not needs_clarification:
        return validated_update(
            state,
            {
                "graph_trace": [{"node": "human_loop", "needs_clarification": False}],
                "post_human_route": next_route,
            },
        )
    candidates = state.get("candidates", []) or []
    pending_action = state.get("pending_action") or task_result.get("action")
    assistant_message = await llm_build_clarification_message(
        state.get("user_message", ""),
        pending_action,
        candidates,
    )
    return validated_update(
        state,
        {
            "assistant_message": assistant_message,
            "status": "needs_clarification",
            "needs_clarification": True,
            "pending_action": pending_action,
            "post_human_route": next_route,
        },
    )


async def response_builder_node(state: AgentState) -> AgentState:
    """
    Функция собирает финальный текст ответа для пользователя
    """
    critic = state.get("critic_result", {})
    intent: Intent = state.get("intent", "unknown")
    knowledge_chunks = state.get("knowledge_result", []) or []
    user_message = state.get("user_message", "")

    calendar_answer = await _build_calendar_answer_via_llm_tool(user_message)
    if calendar_answer:
        final = FinalResponse(
            message=calendar_answer,
            status="success",
            intent=intent,
            needs_user_input=False,
        )
        return validated_update(
            state,
            {
                "final_response": final.model_dump(),
                "assistant_message": final.message,
                "status": final.status,
                "needs_clarification": False,
            },
        )

    forced_status: str | None = None
    forced_message: str | None = None
    if intent in {"plan_day", "plan_week"}:
        forced_message = build_plan_fallback_message(
            intent, state.get("plan_result", {}) or {}, state.get("tasks", []) or []
        )
        forced_status = "success"
    elif critic.get("status") == "invalid_response":
        if intent in {"productivity_advice", "apply_methodology"}:
            forced_status = "success" if knowledge_chunks else "knowledge_without_context"
        else:
            forced_message = "Готово. Если нужно, уточните следующий шаг."
            forced_status = "success"
    elif intent in {"productivity_advice", "apply_methodology"}:
        forced_status = "success" if knowledge_chunks else "knowledge_without_context"
    elif critic.get("status") in {"needs_clarification", "not_found", "knowledge_without_context"}:
        forced_status = critic["status"]

    if forced_message:
        final = FinalResponse(
            message=forced_message,
            status=forced_status or "success",
            intent=intent,
            tasks=state.get("tasks", []) or [],
            candidates=[TaskCandidate(**c) for c in (state.get("candidates", []) or []) if isinstance(c, dict)],
            sources=state.get("sources", []) or [],
            needs_user_input=(forced_status or "success") == "needs_clarification",
            pending_action=state.get("pending_action"),
        )
        return validated_update(
            state,
            {
                "final_response": final.model_dump(),
                "assistant_message": final.message,
                "status": final.status,
                "needs_clarification": final.needs_user_input,
            },
        )

    llm = LLMInterface()
    compact_state = {
        "intent": intent,
        "user_message": user_message,
        "task_result": state.get("task_result", {}),
        "plan_result": state.get("plan_result", {}),
        "critic_result": critic,
        "date_parse": state.get("date_parse", {}),
        "pending_action": state.get("pending_action"),
        "needs_clarification": state.get("needs_clarification", False),
        "candidates": (state.get("candidates", []) or [])[:7],
        "tasks": (state.get("tasks", []) or [])[:12],
        "sources": (state.get("sources", []) or [])[:8],
        "knowledge_result": [
            {"source": chunk.get("source"), "methodology": chunk.get("methodology"), "text": chunk.get("text", "")[:320]}
            for chunk in knowledge_chunks[:6]
        ],
    }
    system = {"role": "system", "content": RESPONSE_BUILDER_SYSTEM}
    user = {"role": "user", "content": f"state={json.dumps(compact_state, ensure_ascii=False, default=str)}"}

    fallback_status = forced_status or ("needs_clarification" if state.get("needs_clarification") else "success")
    fallback_message = ""

    try:
        raw = await llm.chat_completion([system, user], temperature=0.2)
        data = safe_json_loads(raw)
        if isinstance(data, dict):
            message = str(data.get("message") or "").strip()

            if contains_cjk(message):
                strict_system = {
                    "role": "system",
                    "content": (
                        RESPONSE_BUILDER_SYSTEM
                        + "\nВ предыдущей попытке ты использовал не-русские символы. "
                        "Перегенерируй ответ ИСКЛЮЧИТЕЛЬНО кириллицей на русском языке."
                    ),
                }
                try:
                    raw2 = await llm.chat_completion([strict_system, user], temperature=0)
                    data2 = safe_json_loads(raw2)
                    if isinstance(data2, dict):
                        retry_message = str(data2.get("message") or "").strip()
                        if retry_message and not contains_cjk(retry_message):
                            message = retry_message
                            data = data2
                except Exception:
                    pass

            if contains_cjk(message):
                if intent in {"plan_day", "plan_week"}:
                    message = build_plan_fallback_message(
                        intent, state.get("plan_result", {}) or {}, state.get("tasks", []) or []
                    )
                else:
                    message = critic.get("message") or "Готово. Если нужно, уточните следующий шаг."

            llm_status = str(data.get("status") or "").strip() or "success"
            status = forced_status if forced_status else llm_status
            needs_user_input = data.get("needs_user_input")
            if not isinstance(needs_user_input, bool):
                needs_user_input = status == "needs_clarification"
            if status == "needs_clarification":
                needs_user_input = True
            if status == "success":
                needs_user_input = False

            if forced_status == "knowledge_without_context" and (not message or len(message) < 10):
                message = "В локальной базе знаний нет подходящих материалов по этому запросу."
            if forced_status == "success" and intent in {"productivity_advice", "apply_methodology"} and not message:
                message = "Готово."
            if not message:
                message = critic.get("message") or "Уточните, какое действие выполнить."

            if intent in {"productivity_advice", "apply_methodology"} and knowledge_chunks:
                message = append_sources_footer(message, knowledge_chunks)

            final = FinalResponse(
                message=message,
                status=status,
                intent=intent,
                tasks=state.get("tasks", []) or [],
                candidates=[TaskCandidate(**c) for c in (state.get("candidates", []) or []) if isinstance(c, dict)],
                sources=state.get("sources", []) or [],
                needs_user_input=needs_user_input,
                pending_action=state.get("pending_action"),
            )
            return validated_update(
                state,
                {
                    "final_response": final.model_dump(),
                    "assistant_message": final.message,
                    "status": final.status,
                    "needs_clarification": needs_user_input,
                },
            )
    except Exception:
        pass

    if not fallback_message:
        if fallback_status == "knowledge_without_context":
            fallback_message = "В локальной базе знаний нет достаточных данных по вашему запросу."
        elif fallback_status == "needs_clarification":
            fallback_message = critic.get("message") or "Нужно уточнение перед выполнением действия."
        elif intent == "list_tasks" and not state.get("tasks"):
            fallback_message = "У вас нет задач по выбранным фильтрам."
        elif intent in {"plan_day", "plan_week"}:
            fallback_message = build_plan_fallback_message(
                intent, state.get("plan_result", {}) or {}, state.get("tasks", []) or []
            )
        else:
            fallback_message = "Готово. Если нужно, уточните следующий шаг."

    final = FinalResponse(
        message=fallback_message,
        status=fallback_status,
        intent=intent,
        tasks=state.get("tasks", []) or [],
        candidates=[TaskCandidate(**c) for c in (state.get("candidates", []) or []) if isinstance(c, dict)],
        sources=state.get("sources", []) or [],
        needs_user_input=fallback_status == "needs_clarification",
        pending_action=state.get("pending_action"),
    )
    return validated_update(
        state,
        {
            "final_response": final.model_dump(),
            "assistant_message": final.message,
            "status": final.status,
            "needs_clarification": final.needs_user_input,
        },
    )


async def _build_calendar_answer_via_llm_tool(message: str) -> str | None:
    """
    Функция отвечает на календарный вопрос про дату и день недели через date tool
    """
    lower = (message or "").strip().lower()
    if not lower:
        return None
    decision = await llm_select_date_tool_call(message)
    if not decision or not decision.get("use_date_tool"):
        return None
    tool_text = str(decision.get("tool_text") or "").strip() or message
    answer_mode = str(decision.get("answer_mode") or "date_and_weekday").strip()
    if answer_mode not in {"date_only", "weekday_only", "date_and_weekday"}:
        answer_mode = "date_and_weekday"

    payload = await invoke_tool_node(
        DATE_TOOL_NODE,
        "normalize_datetime_tool",
        {"text": tool_text, "timezone": settings.tz},
    )
    if not isinstance(payload, dict):
        return None
    resolved = payload.get("resolvedDateTime")
    if not resolved:
        return None

    llm = LLMInterface()
    system = {"role": "system", "content": CALENDAR_ANSWER_SYSTEM}
    user = {
        "role": "user",
        "content": (
            f"original_message={message}\n"
            f"mode={answer_mode}\n"
            f"timezone={settings.tz}\n"
            f"resolvedDateTime={resolved}"
        ),
    }
    try:
        response = await llm.chat_completion([system, user], temperature=0)
        text = response.strip()
        if text and not contains_cjk(text):
            return text
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(resolved)
    except Exception:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo(settings.tz))
    dt = dt.astimezone(ZoneInfo(settings.tz))
    weekdays = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
    months_genitive = [
        "января", "февраля", "марта", "апреля", "мая", "июня",
        "июля", "августа", "сентября", "октября", "ноября", "декабря",
    ]
    if answer_mode == "date_only":
        return f"{dt.day} {months_genitive[dt.month - 1]} {dt.year} года."
    if answer_mode == "weekday_only":
        return weekdays[dt.weekday()]
    return f"{weekdays[dt.weekday()]}, {dt.day} {months_genitive[dt.month - 1]} {dt.year} года."


async def _task_update(state: AgentState, update: dict[str, Any]) -> AgentState:
    """
    Функция обновляет состояние после работы TaskAgent и проставляет следующий роут
    """
    task_result = update.get("task_result")
    if not isinstance(task_result, dict):
        task_result = state.get("task_result", {})
    post_route = await llm_route_after_task(state.get("intent", "unknown"), task_result)
    payload = dict(update)
    payload["post_task_route"] = post_route
    return validated_update(state, payload)


def memory_agent_node(state: AgentState) -> AgentState:
    """
    Функция сохраняет краткосрочную память сессии после ответа
    """
    memory = MemoryService.get_short_term(state["session_id"])
    if state.get("assistant_message"):
        memory.recent_messages.append({"role": "assistant", "content": state["assistant_message"]})
    MemoryService.save_short_term(memory)
    return validated_update(
        state,
        {"graph_trace": [{"node": "memory", "messages": len(memory.recent_messages)}]},
    )
