export default function ClarificationPicker({ candidates, onPick }) {
  if (!candidates?.length) return null;
  return (
    <div className="clarificationPicker">
      <div className="title">Уточните, какую задачу выбрать:</div>
      {candidates.map((candidate, index) => (
        <button key={candidate.id} onClick={() => onPick(candidate)}>
          {index + 1}. {candidate.title}
        </button>
      ))}
    </div>
  );
}
