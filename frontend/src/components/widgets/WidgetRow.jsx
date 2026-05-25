import FocusCard from "./FocusCard";
import MethodologyCard from "./MethodologyCard";

export default function WidgetRow() {
  return (
    <section className="widgetRow">
      <MethodologyCard />
      <FocusCard />
    </section>
  );
}
