import { formatDateGroup } from "./formatters";

export function groupTasksByDate(tasks) {
  const groups = new Map();
  tasks.forEach((task) => {
    const key = task.deadline ? formatDateGroup(task.deadline) : "Без дедлайна";
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(task);
  });
  return Array.from(groups.entries()).map(([title, items]) => ({ title, items }));
}
