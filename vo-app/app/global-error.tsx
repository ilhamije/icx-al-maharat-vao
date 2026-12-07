"use client";

import "./globals.css";

// The last resort: the root layout itself failed, so no language or theme provider exists. Shows both languages, with plain buttons and no app code.
export default function GlobalError({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <html lang="ar" dir="rtl" data-skin="calm">
      <body>
        <div className="center-screen">
          <section className="card error-page" role="alert">
            <p className="error-code" aria-hidden="true">500</p>
            <h1>تعذّر تشغيل التطبيق</h1>
            <p className="muted">حال أمرٌ ما دون تحميل التطبيق. أعد تحميل الصفحة. إذا تكرر ذلك، أبلغ المسؤول.</p>
            <h2 dir="ltr" style={{ fontSize: "1.1rem" }}>The app could not start</h2>
            <p className="muted" dir="ltr">Something stopped the app from loading. Reload the page. If it keeps happening, tell your administrator.</p>
            <div className="row">
              <button type="button" className="btn" onClick={reset}>إعادة المحاولة · Try again</button>
            </div>
          </section>
        </div>
      </body>
    </html>
  );
}
