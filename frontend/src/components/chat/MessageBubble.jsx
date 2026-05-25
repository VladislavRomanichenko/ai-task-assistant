const FILE_PATTERN = /([A-Za-zА-Яа-я0-9_-]+\.md)/g;
const API_BASE = import.meta.env.VITE_API_BASE || "http://localhost:8000";

function renderContent(content) {
  if (!content) return null;
  const parts = [];
  let lastIndex = 0;
  const text = String(content);
  for (const match of text.matchAll(FILE_PATTERN)) {
    if (match.index > lastIndex) parts.push(text.slice(lastIndex, match.index));
    const filename = match[1];
    parts.push(
      <a
        key={`${filename}-${match.index}`}
        href={`${API_BASE}/api/knowledge/files/${encodeURIComponent(filename)}`}
        target="_blank"
        rel="noreferrer"
        className="sourceLink"
      >
        {filename}
      </a>
    );
    lastIndex = match.index + filename.length;
  }
  if (lastIndex < text.length) parts.push(text.slice(lastIndex));
  return parts;
}

export default function MessageBubble({ role, content }) {
  return <div className={`messageBubble ${role}`}>{renderContent(content)}</div>;
}
