const items = [
  { id: "chat", label: "Чат" },
  { id: "tasks", label: "Мои задачи" },
  { id: "planning", label: "Планирование" },
  { id: "methodology", label: "Методологии" },
  { id: "stats", label: "Статистика" },
];

export default function SidebarNav({ active, onChange }) {
  return (
    <nav className="sidebarNav">
      {items.map((item) => (
        <button key={item.id} className={active === item.id ? "active" : ""} onClick={() => onChange(item.id)}>
          {item.label}
        </button>
      ))}
    </nav>
  );
}
