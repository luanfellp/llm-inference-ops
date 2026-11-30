/** HTTP Basic auth for the console. Works in the proxy (Web Crypto only, no Node APIs). */

export type AuthConfig = { username: string; passwordSha256: string } | null;

export function authConfigFromEnv(env: Record<string, string | undefined> = process.env): AuthConfig {
  const username = env.CONSOLE_USERNAME;
  const passwordSha256 = env.CONSOLE_PASSWORD_SHA256?.toLowerCase();
  return username && passwordSha256 && /^[0-9a-f]{64}$/.test(passwordSha256) ? { username, passwordSha256 } : null;
}

export async function sha256Hex(value: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function timingSafeEqual(a: string, b: string): boolean {
  let diff = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) diff |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  return diff === 0;
}

/** Fails closed: no config, missing or malformed header → false. */
export async function checkBasicAuth(header: string | null, cfg: AuthConfig): Promise<boolean> {
  if (!cfg || !header?.startsWith("Basic ")) return false;
  let decoded: string;
  try {
    decoded = atob(header.slice(6).trim());
  } catch {
    return false;
  }
  const sep = decoded.indexOf(":");
  if (sep < 0) return false;
  const user = decoded.slice(0, sep);
  const hash = await sha256Hex(decoded.slice(sep + 1));
  return timingSafeEqual(user, cfg.username) && timingSafeEqual(hash, cfg.passwordSha256);
}
