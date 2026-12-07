import { NextResponse, type NextRequest } from "next/server";
import { HINT_COOKIE, needsLogin } from "@/lib/sessionHint";

// A signed-out visitor goes to the sign-in page from the server, with no loading screen in between. Whether a session is really valid is
// still decided by the API (see lib/sessionHint.ts: the cookie checked here is only a hint).
export function middleware(req: NextRequest) {
  if (needsLogin(req.nextUrl.pathname, req.cookies.has(HINT_COOKIE))) {
    return NextResponse.redirect(new URL("/login", req.url));
  }
  return NextResponse.next();
}

export const config = { matcher: ["/((?!api|_next/static|_next/image).*)"] };
