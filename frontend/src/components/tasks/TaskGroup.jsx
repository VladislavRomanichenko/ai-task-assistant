import TaskCard from "./TaskCard";

export default function TaskGroup({ title, items, onToggleDone }) {
  return (
    <div className="taskGroup">
      <div className="taskGroupTitle">{title}</div>
      {items.map((task) => (
        <TaskCard key={task.id} task={task} onToggleDone={onToggleDone} />
      ))}
    </div>
  );
}
