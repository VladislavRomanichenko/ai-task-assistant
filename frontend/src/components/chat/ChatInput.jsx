import { useState } from "react";

export default function ChatInput({ disabled, onSend }) {
  const [value, setValue] = useState("");

  const send = () => {
    const msg = value.trim();
    if (!msg) return;
    onSend(msg);
    setValue("");
  };

  return (
    <div className="chatInputBar">
      <input
        value={value}
        onChange={(e) => setValue(e.target.value)}
        placeholder="Напишите сообщение..."
        onKeyDown={(e) => e.key === "Enter" && send()}
      />
      <button onClick={send} disabled={disabled}>
        {disabled ? "..." : "Отправить"}
      </button>
    </div>
  );
}
