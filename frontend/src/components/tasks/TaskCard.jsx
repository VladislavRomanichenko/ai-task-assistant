import { formatDeadline } from "../../utils/formatters";

export default function TaskCard({ task, onToggleDone }) {
  return (
    <div className={`taskCard ${task.status === "done" ? "done" : ""}`}>
      <div className="left">
        <input type="checkbox" checked={task.status === "done"} onChange={() => onToggleDone(task)} />
      </div>
      <div className="right">
        <div className="taskTitle">{task.title}</div>
        <div className="taskMeta">
          <span>{formatDeadline(task.deadline)}</span>
          {task.tag && <span className="tag">{task.tag}</span>}
          <span className={`priority ${task.priority}`}>{task.priority}</span>
          <span className="status">{task.status}</span>
        </div>
      </div>
    </div>
  );
}
