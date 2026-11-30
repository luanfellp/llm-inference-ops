import { describe, expect, it } from "vitest";
import { checkBasicAuth, sha256Hex } from "@/lib/auth";

const header = (u: string, p: string) => `Basic ${btoa(`${u}:${p}`)}`;

describe("checkBasicAuth", async () => {
  const hash = await sha256Hex("s3cret");
  const cfg = { username: "viewer", passwordSha256: hash };

  it("accepts the configured user and password", async () => {
    expect(await checkBasicAuth(header("viewer", "s3cret"), cfg)).toBe(true);
  });
  it("rejects a wrong password, wrong user, missing or malformed header", async () => {
    expect(await checkBasicAuth(header("viewer", "nope"), cfg)).toBe(false);
    expect(await checkBasicAuth(header("admin", "s3cret"), cfg)).toBe(false);
    expect(await checkBasicAuth(null, cfg)).toBe(false);
    expect(await checkBasicAuth("Bearer x", cfg)).toBe(false);
    expect(await checkBasicAuth("Basic !!!", cfg)).toBe(false);
  });
  it("denies everyone when auth is not configured", async () => {
    expect(await checkBasicAuth(header("viewer", "s3cret"), null)).toBe(false);
  });
});
