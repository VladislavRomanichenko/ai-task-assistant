const chips = ["Да, покажи", "Покажи на неделю", "План на день", "Что важного сегодня?"];

export default function QuickChips({ onPick }) {
  return (
    <div className="quickChips">
      {chips.map((chip) => (
        <button key={chip} onClick={() => onPick(chip)}>
          {chip}
        </button>
      ))}
    </div>
  );
}
