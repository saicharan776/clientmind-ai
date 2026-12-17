import { DocumentsView } from "@/components/documents/DocumentsView";
import { DemoScopeGate } from "@/components/layout/DemoScopeGate";

export default function Page() {
  return (
    <DemoScopeGate featureName="Documents">
      <DocumentsView />
    </DemoScopeGate>
  );
}
