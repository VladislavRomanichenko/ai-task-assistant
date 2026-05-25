import SessionsPanel from "./SessionsPanel";
import TaskFiltersPanel from "./TaskFiltersPanel";
import UserProfile from "./UserProfile";

export default function Sidebar({
  activeFilter,
  onFilter,
  onQuickCreate,
  stats,
  sessions,
  loadingSessions,
  activeSessionId,
  onOpenSession,
  onNewSession,
  onDeleteSession,
}) {
  return (
    <aside className="sidebarBox">
      <div>
        <h1>TaskAI</h1>
        <p>AI-ассистент для управления задачами</p>
      </div>
      <button className="primary" onClick={onQuickCreate}>
        + Новая задача
      </button>
      <SessionsPanel
        sessions={sessions}
        loading={loadingSessions}
        activeSessionId={activeSessionId}
        onOpen={onOpenSession}
        onNew={onNewSession}
        onDelete={onDeleteSession}
      />
      <TaskFiltersPanel activeFilter={activeFilter} onFilter={onFilter} />
      <div className="miniStats">
        <div>Всего: {stats.total}</div>
        <div>Сделано: {stats.done}</div>
        <div>Просрочено: {stats.overdue}</div>
      </div>
      <UserProfile />
    </aside>
  );
}
