import Link from "next/link";
import { cookies } from "next/headers";
import { DEFAULT_LANG, LANG_COOKIE, dictionaries, isLang } from "@/lib/i18n";

// The global 404 (an address outside the signed-in area). Server-rendered, so it reads the language cookie itself.
export default async function GlobalNotFound() {
  const stored = (await cookies()).get(LANG_COOKIE)?.value;
  const t = dictionaries[isLang(stored) ? stored : DEFAULT_LANG];
  return (
    <div className="center-screen">
      <section className="card error-page" aria-labelledby="err-title">
        <p className="error-code num" aria-hidden="true">404</p>
        <h1 id="err-title">{t.notFound.title}</h1>
        <p className="muted">{t.notFound.body}</p>
        <div className="row">
          <Link className="btn" href="/">{t.notFound.backTo.replace("{screen}", t.nav.overview)}</Link>
        </div>
      </section>
    </div>
  );
}
