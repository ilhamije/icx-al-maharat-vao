import type { Metadata, Viewport } from "next";
import { cookies } from "next/headers";
import { IBM_Plex_Sans_Arabic } from "next/font/google";
import { AuthProvider } from "@/lib/auth";
import { DEFAULT_LANG, LANG_COOKIE, dirFor, dictionaries, isLang } from "@/lib/i18n";
import { I18nProvider } from "@/lib/i18n/provider";
import { DEFAULT_SKIN, SKIN_COOKIE, isSkin } from "@/lib/theme";
import "./globals.css";
import "./skins.css";

// Covers Arabic and Latin in one family, so the two languages look consistent.
const font = IBM_Plex_Sans_Arabic({
  subsets: ["arabic", "latin"],
  weight: ["400", "500", "600", "700"],
  display: "swap",
  variable: "--font-plex-ar", // the type tokens (--font-body and the others) start from this, see globals.css and skins.css
});

export const metadata: Metadata = {
  title: "Virtual Accountant Office",
  description: "Virtual accounting office",
};

export const viewport: Viewport = {
  themeColor: "#1f3a5f",
  width: "device-width",
  initialScale: 1,
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const stored = (await cookies()).get(LANG_COOKIE)?.value;
  const lang = isLang(stored) ? stored : DEFAULT_LANG;
  const skinStored = (await cookies()).get(SKIN_COOKIE)?.value;
  const skin = isSkin(skinStored) ? skinStored : DEFAULT_SKIN;
  return (
    <html lang={lang} dir={dirFor(lang)} data-skin={skin} className={`${font.className} ${font.variable}`}>
      <head>
        <title>{dictionaries[lang].appName}</title>
      </head>
      <body>
        <I18nProvider lang={lang}>
          <AuthProvider>{children}</AuthProvider>
        </I18nProvider>
      </body>
    </html>
  );
}
