import { CommitmentsView } from "@/components/commitments/CommitmentsView";
import { DemoScopeGate } from "@/components/layout/DemoScopeGate";

export default function Page() {
  return (
    <DemoScopeGate featureName="Commitments">
      <CommitmentsView />
    </DemoScopeGate>
  );
}
