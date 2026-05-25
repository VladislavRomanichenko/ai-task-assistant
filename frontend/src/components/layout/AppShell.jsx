export default function AppShell({ sidebar, chat, tasks, widgets }) {
  return (
    <div className="appShell">
      <div className="shellSidebar">{sidebar}</div>
      <div className="shellChat">{chat}</div>
      <div className="shellTasks">{tasks}</div>
      <div className="shellWidgets">{widgets}</div>
    </div>
  );
}
