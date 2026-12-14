import type { Metadata, Viewport } from "next";
import { cookies } from "next/headers";
import { IBM_Plex_Sans_Arabic, Inter } from "next/font/google";
import { AuthProvider } from "@/lib/auth";
import { DEFAULT_LANG, LANG_COOKIE, dirFor, dictionaries, isLang } from "@/lib/i18n";
import { I18nProvider } from "@/lib/i18n/provider";
import { APPEARANCE_COOKIE, DEFAULT_APPEARANCE, isAppearance } from "@/lib/appearance";
import "./globals.css";
import "./office.css";

// Covers Arabic and Latin in one family, so the two languages look consistent.
const font = IBM_Plex_Sans_Arabic({
  subsets: ["arabic", "latin"],
  weight: ["400", "500", "600", "700"],
  display: "swap",
  variable: "--font-plex-ar", // the type tokens (--font-body and the others) start from this, see globals.css
});

// Latin text in Inter, as in the scope of work's Midnight look (2026-12-14); Arabic has no glyphs in Inter and falls to IBM Plex Sans Arabic.
// next/font serves both from this app (downloaded at build time): no visitor address goes to Google.
const inter = Inter({ subsets: ["latin"], display: "swap", variable: "--font-inter" });

export const metadata: Metadata = {
  title: "Virtual Office",
  description: "Virtual accounting office",
};

export const viewport: Viewport = {
  themeColor: "#0a0c1f",
  width: "device-width",
  initialScale: 1,
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const stored = (await cookies()).get(LANG_COOKIE)?.value;
  const lang = isLang(stored) ? stored : DEFAULT_LANG;
  const look = (await cookies()).get(APPEARANCE_COOKIE)?.value;
  const appearance = isAppearance(look) ? look : DEFAULT_APPEARANCE;
  return (
    <html lang={lang} dir={dirFor(lang)} data-appearance={appearance} className={`${font.className} ${font.variable} ${inter.variable}`}>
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
