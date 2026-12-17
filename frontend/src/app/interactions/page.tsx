import { InteractionsView } from "@/components/interactions/InteractionsView";
import { DemoScopeGate } from "@/components/layout/DemoScopeGate";

export default function Page() {
  return (
    <DemoScopeGate featureName="Interactions">
      <InteractionsView />
    </DemoScopeGate>
  );
}
