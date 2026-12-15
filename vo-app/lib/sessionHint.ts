// A hint, not a session. The real session is the httpOnly refresh cookie, which belongs to the API's own host and which this app's server
// cannot read. This plain cookie only says "this browser was signed in recently", so the server can send a signed-out visitor straight to the
// sign-in page instead of drawing a loading screen first. It holds no secret and grants nothing: the API still decides every request.
export const HINT_COOKIE = "vo_session_hint";
const DAYS = 7;

export function setSessionHint() {
  document.cookie = `${HINT_COOKIE}=1; path=/; max-age=${DAYS * 86400}; samesite=lax`;
}

export function clearSessionHint() {
  document.cookie = `${HINT_COOKIE}=; path=/; max-age=0; samesite=lax`;
}

// Pages that do not need a session (the sign-in page) and files the browser fetches by itself.
const OPEN = [/^\/login(\/|$)/, /^\/_next\//, /^\/icon\.svg$/, /^\/(apple-icon|icon-192|icon-512|icon-maskable-512)\.png$/, /^\/manifest\.webmanifest$/, /^\/favicon\.ico$/];

export function needsLogin(pathname: string, hasHint: boolean): boolean {
  return !hasHint && !OPEN.some((re) => re.test(pathname));
}
