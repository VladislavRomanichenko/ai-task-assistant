from __future__ import annotations

from typing import Any

from langgraph.graph import END, StateGraph
from langgraph.types import Send
from sqlalchemy.orm import Session

from app.agents.nodes import (
    critic_agent_node,
    date_parser_node,
    human_in_the_loop_node,
    knowledge_agent_node,
    memory_agent_node,
    orchestrator_node,
    planning_agent_node,
    response_builder_node,
    target_resolver_node,
    task_agent_node,
)
from app.agents.state import AgentState
from app.agents.tools import reset_current_db, set_current_db


def route_after_task(state: AgentState) -> str | list[Send]:
    """
    Функция возвращает следующий узел графа после Task или Send для параллельных веток
    """
    next_route = state.get("post_task_route")
    if next_route == "both":
        return [Send("knowledge", dict(state)), Send("planning", dict(state))]
    if next_route in {"planning", "critic"}:
        return next_route
    return "critic"


def route_after_knowledge(state: AgentState) -> str:
    """
    Функция возвращает следующий узел графа после Knowledge
    """
    next_route = state.get("post_knowledge_route")
    if next_route in {"planning", "critic"}:
        return next_route
    return "critic"


def route_after_orchestrator(state: AgentState) -> str:
    """
    Функция возвращает следующий узел графа на основе интента из NLU
    """
    route = state.get("route")
    if route in {"task", "knowledge", "planning"}:
        return route
    return "critic"


def route_after_human_loop(state: AgentState) -> str:
    """
    Функция возвращает следующий узел графа после human loop
    """
    next_route = state.get("post_human_route")
    if next_route in {"memory", "response"}:
        return next_route
    return "memory"


class AgentRunner:
    def __init__(self):
        self.graph = self._build_graph()

    def _build_graph(self):
        """
        Функция строит граф LangGraph со всеми узлами и переходами
        """
        graph = StateGraph(AgentState)
        graph.add_node("orchestrator", orchestrator_node)
        graph.add_node("date_parser", date_parser_node)
        graph.add_node("target_resolver", target_resolver_node)
        graph.add_node("task", task_agent_node)
        graph.add_node("knowledge", knowledge_agent_node)
        graph.add_node("planning", planning_agent_node)
        graph.add_node("critic", critic_agent_node)
        graph.add_node("human_loop", human_in_the_loop_node)
        graph.add_node("response", response_builder_node)
        graph.add_node("memory", memory_agent_node)

        graph.set_entry_point("orchestrator")
        graph.add_edge("orchestrator", "date_parser")
        graph.add_edge("date_parser", "target_resolver")
        graph.add_conditional_edges(
            "target_resolver",
            route_after_orchestrator,
            {"task": "task", "knowledge": "knowledge", "planning": "planning", "critic": "critic"},
        )
        graph.add_conditional_edges("task", route_after_task, {"planning": "planning", "critic": "critic"})
        graph.add_conditional_edges("knowledge", route_after_knowledge, {"planning": "planning", "critic": "critic"})
        graph.add_edge("planning", "critic")
        graph.add_edge("critic", "human_loop")
        graph.add_conditional_edges("human_loop", route_after_human_loop, {"response": "response", "memory": "memory"})
        graph.add_edge("response", "memory")
        graph.add_edge("memory", END)
        return graph.compile()

    async def run(self, db: Session, session_id: str, user_id: str, message: str) -> dict[str, Any]:
        """
        Функция запускает граф и возвращает финальный ответ для API
        """
        token = set_current_db(db)
        try:
            initial: AgentState = {
                "db": db,
                "session_id": session_id,
                "user_id": user_id,
                "user_message": message,
                "tasks": [],
                "candidates": [],
                "sources": [],
                "graph_trace": [],
            }
            out = await self.graph.ainvoke(initial)
        finally:
            reset_current_db(token)
        final = out.get("final_response") or {}
        return {
            "message": final.get("message") or out.get("assistant_message", ""),
            "status": final.get("status") or out.get("status", "success"),
            "intent": final.get("intent") or out.get("intent", "unknown"),
            "tasks": final.get("tasks") or out.get("tasks", []),
            "needsClarification": final.get("needs_user_input")
            if isinstance(final.get("needs_user_input"), bool)
            else out.get("needs_clarification", False),
            "pendingAction": final.get("pending_action") or out.get("pending_action"),
            "candidates": final.get("candidates") or out.get("candidates", []),
            "sources": final.get("sources") or out.get("sources", []),
            "contextUpdated": out.get("context_updated", False),
        }

    async def run_stream(self, db: Session, session_id: str, user_id: str, message: str):
        """
        Функция стримит обновления графа для streaming endpoint
        """
        token = set_current_db(db)
        try:
            initial: AgentState = {
                "db": db,
                "session_id": session_id,
                "user_id": user_id,
                "user_message": message,
                "tasks": [],
                "candidates": [],
                "sources": [],
                "graph_trace": [],
            }
            async for chunk in self.graph.astream(initial, stream_mode="updates"):
                yield chunk
        finally:
            reset_current_db(token)
