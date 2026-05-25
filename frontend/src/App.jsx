import { useEffect } from "react";
import AppShell from "./components/layout/AppShell";
import Sidebar from "./components/sidebar/Sidebar";
import ChatPanel from "./components/chat/ChatPanel";
import TaskPanel from "./components/tasks/TaskPanel";
import WidgetRow from "./components/widgets/WidgetRow";
import { useTasks } from "./hooks/useTasks";
import { useChat } from "./hooks/useChat";

export default function App() {
  const tasks = useTasks();
  const chat = useChat({ onTasksRefresh: () => tasks.applyFilter(tasks.activeFilter) });

  useEffect(() => {
    tasks.loadTasks().catch(() => undefined);
  }, []);

  return (
    <AppShell
      sidebar={
        <Sidebar
          activeFilter={tasks.activeFilter}
          onFilter={tasks.applyFilter}
          stats={tasks.stats}
          onQuickCreate={() => chat.sendMessage("Добавь задачу ")}
          sessions={chat.sessions}
          loadingSessions={chat.loadingSessions}
          activeSessionId={chat.sessionId}
          onOpenSession={chat.openSession}
          onNewSession={chat.startNewSession}
          onDeleteSession={chat.removeSession}
        />
      }
      chat={
        <ChatPanel
          messages={chat.messages}
          loading={chat.loadingChat}
          candidates={chat.lastCandidates}
          onSend={chat.sendMessage}
          onPickCandidate={chat.pickClarificationCandidate}
        />
      }
      tasks={<TaskPanel tasks={tasks.tasks} loading={tasks.loadingTasks} onToggleDone={tasks.toggleDone} />}
      widgets={<WidgetRow />}
    />
  );
}
