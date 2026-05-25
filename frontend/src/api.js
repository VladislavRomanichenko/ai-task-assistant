const API_BASE = import.meta.env.VITE_API_BASE || "http://localhost:8000";

export async function sendChat(message, sessionId = "session_1", userId = "default_user") {
  const resp = await fetch(`${API_BASE}/api/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, sessionId, userId }),
  });
  if (!resp.ok) throw new Error("Chat request failed");
  return resp.json();
}

export async function listSessions(userId = "default_user") {
  const query = userId ? `?userId=${encodeURIComponent(userId)}` : "";
  const resp = await fetch(`${API_BASE}/api/sessions${query}`);
  if (!resp.ok) throw new Error("Sessions request failed");
  return resp.json();
}

export async function getSession(sessionId) {
  const resp = await fetch(`${API_BASE}/api/sessions/${encodeURIComponent(sessionId)}`);
  if (!resp.ok) throw new Error("Session not found");
  return resp.json();
}

export async function deleteSession(sessionId) {
  const resp = await fetch(`${API_BASE}/api/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
  });
  if (!resp.ok) throw new Error("Session delete failed");
  return resp.json();
}

export async function listTasks(params = {}) {
  const query = new URLSearchParams(
    Object.entries(params).filter(([, value]) => value !== undefined && value !== null && value !== "")
  ).toString();
  const resp = await fetch(`${API_BASE}/api/tasks${query ? `?${query}` : ""}`);
  if (!resp.ok) throw new Error("Tasks request failed");
  return resp.json();
}

export async function createTask(payload) {
  const resp = await fetch(`${API_BASE}/api/tasks`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) throw new Error("Create task failed");
  return resp.json();
}

export async function updateTask(taskId, patch) {
  const resp = await fetch(`${API_BASE}/api/tasks/${taskId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
  if (!resp.ok) throw new Error("Update task failed");
  return resp.json();
}

export async function deleteTask(taskId) {
  const resp = await fetch(`${API_BASE}/api/tasks/${taskId}`, {
    method: "DELETE",
  });
  if (!resp.ok) throw new Error("Delete task failed");
  return resp.json();
}

export async function searchKnowledge(query, topK = 4) {
  const resp = await fetch(`${API_BASE}/api/knowledge/search?q=${encodeURIComponent(query)}&top_k=${topK}`);
  if (!resp.ok) throw new Error("Knowledge search failed");
  return resp.json();
}
