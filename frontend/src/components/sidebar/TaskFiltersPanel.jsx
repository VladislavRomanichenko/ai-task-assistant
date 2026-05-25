const filterItems = [
  { id: "today", label: "Сегодня" },
  { id: "tomorrow", label: "Завтра" },
  { id: "week", label: "Неделя" },
  { id: "overdue", label: "Просроченные" },
  { id: "all", label: "Все задачи" },
  { id: "not_done", label: "Без статуса" },
  { id: "done", label: "Выполненные" },
];

export default function TaskFiltersPanel({ activeFilter, onFilter }) {
  return (
    <div className="taskFiltersPanel">
      <h4>Фильтры задач</h4>
      {filterItems.map((f) => (
        <button key={f.id} className={activeFilter === f.id ? "active" : ""} onClick={() => onFilter(f.id)}>
          {f.label}
        </button>
      ))}
    </div>
  );
}
