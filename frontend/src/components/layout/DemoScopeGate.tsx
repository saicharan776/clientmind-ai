"use client";

import { useAuthSession } from "@/hooks/useAuthSession";
import Workspace from "@/components/Workspace";

export function DemoScopeGate({
  featureName,
  children,
}: {
  featureName: string;
  children?: React.ReactNode;
}) {
  const auth = useAuthSession();
  if (auth.isDemoMode) return <>{children}</>;
  return (
    <Workspace
      key={auth.activeWorkspace?.business_id + ":" + featureName}
      section={featureName}
    />
  );
}
