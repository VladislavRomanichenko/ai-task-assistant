import json
from typing import Any

from app.agents.prompts import CRITIC_SYSTEM
from app.llm.interface import LLMInterface


class CriticService:
    @staticmethod
    async def validate(state: dict[str, Any]) -> dict[str, Any]:
        llm = LLMInterface()
        compact_state = {
            "intent": state.get("intent"),
            "task_result": state.get("task_result", {}),
            "date_resolution": state.get("date_resolution", {}),
            "knowledge_result_len": len(state.get("knowledge_result", [])),
            "needs_clarification": bool(state.get("needs_clarification")),
        }
        try:
            raw = await llm.chat_completion(
                [
                    {"role": "system", "content": CRITIC_SYSTEM},
                    {
                        "role": "user",
                        "content": f"state={json.dumps(compact_state, ensure_ascii=False)}",
                    },
                ],
                temperature=0,
            )
            data = json.loads(raw.strip().strip("`").replace("json", "", 1).strip())
            if isinstance(data, dict):
                status = str(data.get("status", "ok"))
                message = str(data.get("message", "") or "")
                if status in {"ok", "needs_clarification", "not_found", "knowledge_without_context"}:
                    return {"status": status, "message": message}
        except Exception:
            pass
        return {"status": "ok", "message": ""}
