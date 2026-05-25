import MessageBubble from "./MessageBubble";
import QuickChips from "./QuickChips";
import ClarificationPicker from "./ClarificationPicker";
import ChatInput from "./ChatInput";

export default function ChatPanel({ messages, loading, candidates, onSend, onPickCandidate }) {
  return (
    <section className="chatBox">
      <div className="chatHeader">
        <h2>Чат с ассистентом</h2>
      </div>
      <div className="chatMessages">
        {messages.map((m, idx) => (
          <MessageBubble key={idx} role={m.role} content={m.content} />
        ))}
        {loading && (
          <div className="messageBubble assistant typingBubble">
            <span className="typingDot" />
            <span className="typingDot" />
            <span className="typingDot" />
          </div>
        )}
      </div>
      <ClarificationPicker candidates={candidates} onPick={onPickCandidate} />
      <QuickChips onPick={onSend} />
      <ChatInput disabled={loading} onSend={onSend} />
    </section>
  );
}
