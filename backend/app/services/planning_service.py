from datetime import datetime, timedelta
import re
from typing import Any


class PlanningService:
    @staticmethod
    def extract_available_hours(message: str, fallback: int = 6) -> int:
        lowered = message.lower()
        match = re.search(r"(\d+)\s*(час|часа|часов)", lowered)
        if match:
            return max(1, min(16, int(match.group(1))))
        return fallback

    @staticmethod
    def estimate_task_hours(task: dict[str, Any]) -> float:
        if task.get("priority") == "high":
            return 2.0
        if task.get("priority") == "medium":
            return 1.5
        return 1.0

    @staticmethod
    def _sort_for_focus(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return sorted(
            tasks,
            key=lambda t: (
                t.get("deadline") is None,
                t.get("deadline") or "9999-12-31T23:59:59",
                t.get("priority") != "high",
                t.get("priority") != "medium",
            ),
        )

    @classmethod
    def plan_day(cls, tasks: list[dict[str, Any]], available_hours: int) -> dict[str, Any]:
        ordered = cls._sort_for_focus(tasks)
        focus: list[dict[str, Any]] = []
        deferred: list[dict[str, Any]] = []
        used = 0.0
        for task in ordered:
            estimate = cls.estimate_task_hours(task)
            if used + estimate <= available_hours:
                focus.append(task)
                used += estimate
            else:
                deferred.append(task)

        rationale = [
            "Сначала задачи с ближайшими дедлайнами.",
            "Высокий приоритет выполняется раньше низкого.",
        ]
        if deferred:
            rationale.append("Обнаружен перегруз: часть задач предложено перенести.")
        return {
            "mode": "day",
            "focus": focus,
            "deferred": deferred,
            "rationale": rationale,
        }

    @classmethod
    def plan_week(cls, tasks: list[dict[str, Any]]) -> dict[str, Any]:
        now = datetime.now()
        week_end = now + timedelta(days=(6 - now.weekday()))
        week_tasks: list[dict[str, Any]] = []
        for t in tasks:
            deadline = t.get("deadline")
            if not deadline:
                week_tasks.append(t)
                continue
            try:
                dt = datetime.fromisoformat(str(deadline).replace("Z", "+00:00"))
            except Exception:
                week_tasks.append(t)
                continue
            if dt.date() <= week_end.date():
                week_tasks.append(t)
        ordered = cls._sort_for_focus(week_tasks)
        return {
            "mode": "week",
            "focus": ordered[:7],
            "deferred": ordered[7:],
            "rationale": ["Неделя распланирована по дедлайнам и приоритетам."],
        }

    @classmethod
    def apply_methodology(cls, methodology: str, tasks: list[dict[str, Any]]) -> dict[str, Any]:
        meth = methodology.lower()
        if "эйзенхау" not in meth:
            plan = cls.plan_day(tasks, available_hours=6)
            plan["mode"] = "methodology"
            plan["methodology"] = methodology
            return plan

        buckets = {
            "urgent_important": [],
            "important_not_urgent": [],
            "urgent_not_important": [],
            "not_urgent_not_important": [],
        }
        for task in tasks:
            prio = task.get("priority")
            has_deadline = task.get("deadline") is not None
            if prio == "high" and has_deadline:
                buckets["urgent_important"].append(task)
            elif prio == "high":
                buckets["important_not_urgent"].append(task)
            elif has_deadline:
                buckets["urgent_not_important"].append(task)
            else:
                buckets["not_urgent_not_important"].append(task)

        return {
            "mode": "methodology",
            "methodology": "eisenhower_matrix",
            "focus": buckets["urgent_important"] + buckets["important_not_urgent"],
            "deferred": buckets["not_urgent_not_important"],
            "buckets": buckets,
            "rationale": [
                "Разложил задачи по матрице Эйзенхауэра.",
                "Сначала квадранты срочно+важно и важно+не срочно.",
            ],
        }
