import { AssistantView } from "@/components/assistant/AssistantView";
import { DemoScopeGate } from "@/components/layout/DemoScopeGate";

export default function Page() {
  return (
    <DemoScopeGate featureName="AI Assistant">
      <AssistantView />
    </DemoScopeGate>
  );
}
