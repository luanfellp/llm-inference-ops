import { NextResponse, type NextRequest } from "next/server";
import { authConfigFromEnv, checkBasicAuth } from "@/lib/auth";

/**
 * Every page and API route requires HTTP Basic auth. Fails closed when CONSOLE_USERNAME /
 * CONSOLE_PASSWORD_SHA256 are not set. CONSOLE_AUTH_DISABLED=1 is honoured only outside production
 * (local development against the CPU demo).
 */
export async function proxy(request: NextRequest) {
  if (process.env.CONSOLE_AUTH_DISABLED === "1" && process.env.NODE_ENV !== "production") {
    return NextResponse.next();
  }
  if (await checkBasicAuth(request.headers.get("authorization"), authConfigFromEnv())) {
    return NextResponse.next();
  }
  return new NextResponse("Authentication required", {
    status: 401,
    headers: { "WWW-Authenticate": 'Basic realm="InferenceOps", charset="UTF-8"' },
  });
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|_next/webpack-hmr|_next/hmr|favicon.ico).*)"],
};
