import { test } from "node:test";
import assert from "node:assert/strict";
import { recoveryTokens, passwordError, verifyRecovery } from "@/lib/recovery";

test("password recovery rejects missing, expired and unrelated links", async () => {
  for (const hash of ["", "#error=access_denied&error_code=otp_expired", "#type=recovery&access_token=a",
    "#type=signup&access_token=a&refresh_token=b", "#type=recovery&error=expired&access_token=a&refresh_token=b"]) {
    assert.equal(recoveryTokens(hash), null);
    await assert.rejects(verifyRecovery("", "", hash), /Invalid recovery link/);
  }
});

test("recovery fragments require both tokens", () => {
  assert.deepEqual(recoveryTokens("#access_token=a&refresh_token=b&type=recovery"), {
    access_token: "a", refresh_token: "b",
  });
});

test("both password fields must match without trimming", () => {
  assert.ok(passwordError("short", "short"));
  assert.ok(passwordError("password1", "password1 "));
  assert.equal(passwordError("password1", "password1"), "");
});
