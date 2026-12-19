import test from "node:test";
import assert from "node:assert/strict";
import {
  ALL_ADMIN_CAPABILITIES,
  type AdminCapability,
  type WorkspaceMembershipApi,
} from "@/types/api";

function canSeeTeamNav(ws: WorkspaceMembershipApi | null): boolean {
  if (!ws) return false;
  return (
    ws.role === "owner" ||
    Boolean(ws.is_founder) ||
    (ws.access_kind === "admin" && Boolean(ws.capabilities?.includes("team")))
  );
}

test("ALL_ADMIN_CAPABILITIES exposes exact 11 company capabilities", () => {
  assert.equal(ALL_ADMIN_CAPABILITIES.length, 11);
  assert.ok(ALL_ADMIN_CAPABILITIES.includes("team"));
  assert.ok(ALL_ADMIN_CAPABILITIES.includes("clients"));
  assert.ok(ALL_ADMIN_CAPABILITIES.includes("projects"));
  assert.ok(ALL_ADMIN_CAPABILITIES.includes("review"));
});

test("Team navigation respects founder & delegated 'team' capability without employee fallback", () => {
  const base: WorkspaceMembershipApi = {
    business_id: "b1",
    business_name: "Acme",
    business_slug: "acme-1",
    hindsight_bank_id: "biz_b1",
    bank_status: "ready",
    role: "employee",
    status: "active",
  };
  const standardEmp: WorkspaceMembershipApi = { ...base, access_kind: "employee", job: "developer" };
  const adminNoTeam: WorkspaceMembershipApi = {
    ...base,
    access_kind: "admin",
    capabilities: ["clients", "projects"] as AdminCapability[],
  };
  const adminWithTeam: WorkspaceMembershipApi = {
    ...base,
    access_kind: "admin",
    capabilities: ["team"] as AdminCapability[],
  };
  const founder: WorkspaceMembershipApi = {
    ...base,
    role: "owner",
    is_founder: true,
    access_kind: "admin",
  };

  assert.equal(canSeeTeamNav(standardEmp), false);
  assert.equal(canSeeTeamNav(adminNoTeam), false);
  assert.equal(canSeeTeamNav(adminWithTeam), true);
  assert.equal(canSeeTeamNav(founder), true);
});
