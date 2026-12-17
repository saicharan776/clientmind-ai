import { DemoScopeGate } from "@/components/layout/DemoScopeGate";
import { PortalView } from "@/components/portal/PortalView";

export default function Page() {
  return (
    <DemoScopeGate featureName="Client Portal">
      <PortalView />
    </DemoScopeGate>
  );
}
