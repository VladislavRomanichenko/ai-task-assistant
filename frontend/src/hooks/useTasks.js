import { useCallback, useMemo, useState } from "react";
import { listTasks, updateTask } from "../api";

export function useTasks() {
  const [tasks, setTasks] = useState([]);
  const [allTasks, setAllTasks] = useState([]);
  const [loadingTasks, setLoadingTasks] = useState(false);
  const [activeFilter, setActiveFilter] = useState("all");

  const loadTasks = useCallback(async (filterParams = {}) => {
    setLoadingTasks(true);
    try {
      const hasFilters = Object.keys(filterParams).length > 0;
      if (!hasFilters) {
        const data = await listTasks();
        setTasks(data);
        setAllTasks(data);
        return;
      }
      const [filtered, full] = await Promise.all([listTasks(filterParams), listTasks()]);
      setTasks(filtered);
      setAllTasks(full);
    } finally {
      setLoadingTasks(false);
    }
  }, []);

  const applyFilter = useCallback(
    async (filterId) => {
      setActiveFilter(filterId);
      const now = new Date();
      if (filterId === "today") {
        const start = new Date(now);
        start.setHours(0, 0, 0, 0);
        const end = new Date(now);
        end.setHours(23, 59, 59, 0);
        return loadTasks({ dateFrom: start.toISOString(), dateTo: end.toISOString() });
      }
      if (filterId === "tomorrow") {
        const day = new Date(now.getTime() + 24 * 60 * 60 * 1000);
        const start = new Date(day);
        start.setHours(0, 0, 0, 0);
        const end = new Date(day);
        end.setHours(23, 59, 59, 0);
        return loadTasks({ dateFrom: start.toISOString(), dateTo: end.toISOString() });
      }
      if (filterId === "week") {
        const start = new Date(now);
        start.setDate(now.getDate() - now.getDay() + 1);
        start.setHours(0, 0, 0, 0);
        const end = new Date(start);
        end.setDate(start.getDate() + 6);
        end.setHours(23, 59, 59, 0);
        return loadTasks({ dateFrom: start.toISOString(), dateTo: end.toISOString() });
      }
      if (filterId === "overdue") return loadTasks({ overdue: true });
      if (filterId === "done") return loadTasks({ status: "done" });
      if (filterId === "in_progress") return loadTasks({ status: "in_progress" });
      if (filterId === "not_done") return loadTasks({ status: "not_done" });
      return loadTasks();
    },
    [loadTasks]
  );

  const toggleDone = useCallback(
    async (task) => {
      const nextStatus = task.status === "done" ? "todo" : "done";
      await updateTask(task.id, { status: nextStatus });
      await applyFilter(activeFilter);
    },
    [activeFilter, applyFilter]
  );

  const stats = useMemo(
    () => ({
      total: allTasks.length,
      done: allTasks.filter((t) => t.status === "done").length,
      inProgress: allTasks.filter((t) => t.status !== "done").length,
      overdue: allTasks.filter((t) => {
        if (!t.deadline || t.status === "done") return false;
        const deadlineMs = new Date(t.deadline).getTime();
        return Number.isFinite(deadlineMs) && deadlineMs < Date.now();
      }).length,
    }),
    [allTasks]
  );

  return {
    tasks,
    stats,
    loadingTasks,
    activeFilter,
    setTasks,
    loadTasks,
    applyFilter,
    toggleDone,
  };
}
