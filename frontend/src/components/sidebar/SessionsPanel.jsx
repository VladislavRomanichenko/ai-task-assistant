import { useMemo, useState } from "react";

function formatDateLabel(iso) {
  if (!iso) return "Без даты";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "Без даты";
  const today = new Date();
  const yest = new Date();
  yest.setDate(today.getDate() - 1);
  const isSame = (a, b) =>
    a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
  if (isSame(date, today)) return "Сегодня";
  if (isSame(date, yest)) return "Вчера";
  return date.toLocaleDateString("ru-RU", { day: "2-digit", month: "long", year: "numeric" });
}

function formatTime(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
}

export default function SessionsPanel({
  sessions,
  loading,
  activeSessionId,
  onOpen,
  onNew,
  onDelete,
}) {
  const [open, setOpen] = useState(true);

  const grouped = useMemo(() => {
    const buckets = new Map();
    for (const session of sessions || []) {
      const label = formatDateLabel(session.createdAt || session.updatedAt);
      if (!buckets.has(label)) buckets.set(label, []);
      buckets.get(label).push(session);
    }
    return Array.from(buckets.entries());
  }, [sessions]);

  return (
    <div className="sessionsPanel">
      <div className="sessionsHeader">
        <button className="sessionsToggle" onClick={() => setOpen((v) => !v)}>
          <span>История чатов</span>
          <span className="chev">{open ? "▾" : "▸"}</span>
        </button>
        <button className="sessionsNew" onClick={onNew} title="Новый чат">
          +
        </button>
      </div>
      {open && (
        <div className="sessionsBody">
          {loading && <div className="sessionsHint">Загрузка...</div>}
          {!loading && (!sessions || sessions.length === 0) && (
            <div className="sessionsHint">Пока нет сохранённых сессий.</div>
          )}
          {grouped.map(([label, items]) => (
            <div className="sessionsGroup" key={label}>
              <div className="sessionsGroupTitle">{label}</div>
              {items.map((session) => {
                const active = session.sessionId === activeSessionId;
                return (
                  <div key={session.sessionId} className={`sessionItem${active ? " active" : ""}`}>
                    <button className="sessionRow" onClick={() => onOpen(session.sessionId)}>
                      <div className="sessionPreview">{session.preview || "Без сообщения"}</div>
                      <div className="sessionMeta">
                        <span>{formatTime(session.updatedAt || session.createdAt)}</span>
                        <span>· {session.turnCount} реп.</span>
                      </div>
                    </button>
                    <button
                      className="sessionDelete"
                      onClick={(e) => {
                        e.stopPropagation();
                        onDelete(session.sessionId);
                      }}
                      title="Удалить чат"
                    >
                      ×
                    </button>
                  </div>
                );
              })}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
