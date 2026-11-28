# vo-app

Virtual Accountant Office web app. Next.js 15 (App Router), React 19, TypeScript. Arabic (right to left) is
the default; English is one click away. Mobile and desktop.

## Run locally

    cd /Users/ilham/Runway/Work/al-maharat-vao/vao/vo-app
    cp .env.example .env.local      # NEXT_PUBLIC_API_URL, the vo-api address
    npm install
    npm run dev                     # http://localhost:3000

vo-api must be running (see its README) with a user created by its CLI.

    npm run typecheck
    npm test
    npm run build

## How it works

- Language: cookie `vo_lang` ("ar" default). The server layout reads it and sets `lang` and `dir` on
  `<html>`, so there is no flash. The switcher sets the cookie, refreshes, and saves the choice on the
  account (`PATCH /me`). On a new device the account's language is adopted once.
- Text lives in `lib/i18n/en.ts` and `lib/i18n/ar.ts`. A test fails if the two differ in keys.
  The Arabic is a draft: have a native speaker review it.
- CSS uses logical properties (`margin-inline`, `inset-inline-start`), so one stylesheet serves both
  directions.
- Auth: the access token stays in memory (`lib/api.ts`). The refresh token is an httpOnly cookie that
  vo-api sets; on page load the app calls `/auth/refresh` to restore the session. Refresh calls are
  shared so only one runs at a time.
- Menu: `lib/screens.ts` maps each screen to the capabilities vo-api returns from `/me`. The server still
  enforces every permission; hiding a menu item is only convenience.

## Built / not built

Built: login, shell with role-based menu, language switcher, settings (language, password), admin screen
(list, add, edit, deactivate, reset password; you cannot change your own role or deactivate yourself).
Placeholders ("Coming soon"): Ask, Dashboards, Review Queue, Alerts, Reports, Knowledge and Rules.
Not built: service worker (offline, push), tests of the screens in a
browser.
