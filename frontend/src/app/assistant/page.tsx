"use client";

import { useAuthSession } from "@/hooks/useAuthSession";
import { AssistantView } from "@/components/assistant/AssistantView";
import { LiveAiPanel } from "@/components/assistant/LiveAiPanel";

export default function Page() {
  const auth = useAuthSession();
  if (auth.isDemoMode) {
    return <AssistantView />;
  }
  return (
    <div className="animate-fade-in space-y-6">
      <LiveAiPanel />
    </div>
  );
}
