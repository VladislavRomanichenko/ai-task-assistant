export default function StatisticsBar({ stats }) {
  return (
    <div className="widgetCard statsBar">
      <h3>Статистика</h3>
      <div className="statsRow">
        <div>
          <strong>{stats.done}</strong>
          <span>Выполнено</span>
        </div>
        <div>
          <strong>{stats.inProgress}</strong>
          <span>В процессе</span>
        </div>
        <div>
          <strong>{stats.overdue}</strong>
          <span>Просрочено</span>
        </div>
      </div>
    </div>
  );
}
