import { groupTasksByDate } from "../../utils/groupTasksByDate";
import TaskGroup from "./TaskGroup";

export default function TaskPanel({ tasks, onToggleDone, loading }) {
  const groups = groupTasksByDate(tasks);
  return (
    <section className="taskPanelBox">
      <h2>Мои задачи</h2>
      {loading && <div className="loading">Загрузка задач...</div>}
      {!loading && groups.length === 0 && <div className="empty">Нет задач для отображения</div>}
      {groups.map((group) => (
        <TaskGroup key={group.title} title={group.title} items={group.items} onToggleDone={onToggleDone} />
      ))}
    </section>
  );
}
