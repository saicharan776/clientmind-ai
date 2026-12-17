import { DemoScopeGate } from "@/components/layout/DemoScopeGate";
import { TeamView } from "@/components/team/TeamView";

export default function Page() {
  return (
    <DemoScopeGate featureName="Team Management">
      <TeamView />
    </DemoScopeGate>
  );
}
