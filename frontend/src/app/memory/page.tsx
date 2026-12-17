import { DemoScopeGate } from "@/components/layout/DemoScopeGate";
import { MemoryView } from "@/components/memory/MemoryView";

export default function Page() {
  return (
    <DemoScopeGate featureName="Memory Intelligence">
      <MemoryView />
    </DemoScopeGate>
  );
}
