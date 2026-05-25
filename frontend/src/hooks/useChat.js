import { useCallback, useEffect, useState } from "react";
import { deleteSession, getSession, listSessions, sendChat } from "../api";

const STORAGE_KEY = "taskai.sessionId";
const GREETING = { role: "assistant", content: "Привет! Я помогу управлять задачами через чат." };

function createSessionId() {
  const now = new Date();
  const stamp = `${now.getFullYear()}${String(now.getMonth() + 1).padStart(2, "0")}${String(now.getDate()).padStart(2, "0")}-${String(now.getHours()).padStart(2, "0")}${String(now.getMinutes()).padStart(2, "0")}${String(now.getSeconds()).padStart(2, "0")}`;
  const rnd = Math.random().toString(36).slice(2, 8);
  return `session_${stamp}_${rnd}`;
}

function loadStoredSessionId() {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored) return stored;
  } catch (_) {
    void 0;
  }
  return null;
}

function persistSessionId(id) {
  try {
    localStorage.setItem(STORAGE_KEY, id);
  } catch (_) {
    void 0;
  }
}

export function useChat({ onTasksRefresh }) {
  const [sessionId, setSessionId] = useState(() => loadStoredSessionId() || createSessionId());
  const [messages, setMessages] = useState([GREETING]);
  const [loadingChat, setLoadingChat] = useState(false);
  const [lastCandidates, setLastCandidates] = useState([]);
  const [sessions, setSessions] = useState([]);
  const [loadingSessions, setLoadingSessions] = useState(false);

  const refreshSessions = useCallback(async () => {
    setLoadingSessions(true);
    try {
      const data = await listSessions();
      setSessions(data.sessions || []);
    } catch (_) {
      setSessions([]);
    } finally {
      setLoadingSessions(false);
    }
  }, []);

  useEffect(() => {
    persistSessionId(sessionId);
  }, [sessionId]);

  useEffect(() => {
    refreshSessions();
  }, [refreshSessions]);

  const sendMessage = async (text) => {
    const message = (text || "").trim();
    if (!message || loadingChat) return null;
    setLoadingChat(true);
    setMessages((prev) => [...prev, { role: "user", content: message }]);
    try {
      const data = await sendChat(message, sessionId);
      setMessages((prev) => [...prev, { role: "assistant", content: data.message }]);
      setLastCandidates(data.candidates || []);
      if (onTasksRefresh) await onTasksRefresh();
      refreshSessions();
      return data;
    } catch (error) {
      setMessages((prev) => [...prev, { role: "assistant", content: "Ошибка при обработке сообщения. Попробуйте еще раз." }]);
      return null;
    } finally {
      setLoadingChat(false);
    }
  };

  const startNewSession = useCallback(() => {
    const id = createSessionId();
    setSessionId(id);
    setMessages([GREETING]);
    setLastCandidates([]);
  }, []);

  const openSession = useCallback(async (id) => {
    if (!id) return;
    setLoadingChat(true);
    try {
      const data = await getSession(id);
      setSessionId(id);
      const history = (data.messages || []).map((m) => ({ role: m.role, content: m.content }));
      setMessages(history.length ? history : [GREETING]);
      setLastCandidates([]);
    } catch (_) {
      setMessages([GREETING, { role: "assistant", content: "Не удалось загрузить сессию." }]);
    } finally {
      setLoadingChat(false);
    }
  }, []);

  const removeSession = useCallback(
    async (id) => {
      try {
        await deleteSession(id);
      } catch (_) {
        void 0;
      }
      await refreshSessions();
      if (id === sessionId) {
        startNewSession();
      }
    },
    [sessionId, startNewSession, refreshSessions]
  );

  const pickClarificationCandidate = async (candidate) => sendMessage(candidate.title);

  return {
    sessionId,
    messages,
    setMessages,
    loadingChat,
    lastCandidates,
    sendMessage,
    pickClarificationCandidate,
    sessions,
    loadingSessions,
    refreshSessions,
    openSession,
    startNewSession,
    removeSession,
  };
}
