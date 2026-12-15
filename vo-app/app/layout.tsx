import type { Metadata, Viewport } from "next";
import { cookies } from "next/headers";
import { IBM_Plex_Mono, IBM_Plex_Sans_Arabic, Reem_Kufi } from "next/font/google";
import { AuthProvider } from "@/lib/auth";
import { DEFAULT_LANG, LANG_COOKIE, dirFor, dictionaries, isLang } from "@/lib/i18n";
import { I18nProvider } from "@/lib/i18n/provider";
import { APPEARANCE_COOKIE, DEFAULT_APPEARANCE, THEME_COLOR, isAppearance } from "@/lib/appearance";
import { DEFAULT_PALETTE, PALETTE_COOKIE, isPalette } from "@/lib/palette";
import "./globals.css";
import "./office.css";

// Covers Arabic and Latin in one family, so the two languages look consistent.
const font = IBM_Plex_Sans_Arabic({
  subsets: ["arabic", "latin"],
  weight: ["400", "500", "600", "700"],
  display: "swap",
  variable: "--font-plex-ar", // the type tokens (--font-body and the others) start from this, see globals.css
});

// The Diwan design's type (design/Diwan-Handoff, chosen 2026-12-14): Reem Kufi for page titles, IBM Plex Sans Arabic for all text in both
// languages, IBM Plex Mono for figures and codes. next/font serves all three from this app (downloaded at build time): no visitor address goes
// to Google.
const head = Reem_Kufi({ subsets: ["arabic", "latin"], weight: ["600", "700"], display: "swap", variable: "--font-reem" });
const mono = IBM_Plex_Mono({ subsets: ["latin"], weight: ["400", "500", "600"], display: "swap", variable: "--font-plex-mono" });

export const metadata: Metadata = {
  title: "Virtual Office",
  description: "Virtual accounting office",
  appleWebApp: { capable: true, title: "Virtual Office", statusBarStyle: "default" }, // the name under the icon on an iPhone
};

// No viewport-fit=cover: the phone itself then keeps the page clear of the notch and the home bar.
export async function generateViewport(): Promise<Viewport> {
  const look = (await cookies()).get(APPEARANCE_COOKIE)?.value;
  return { themeColor: THEME_COLOR[isAppearance(look) ? look : DEFAULT_APPEARANCE], width: "device-width", initialScale: 1 };
}

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const stored = (await cookies()).get(LANG_COOKIE)?.value;
  const lang = isLang(stored) ? stored : DEFAULT_LANG;
  const look = (await cookies()).get(APPEARANCE_COOKIE)?.value;
  const appearance = isAppearance(look) ? look : DEFAULT_APPEARANCE;
  const colours = (await cookies()).get(PALETTE_COOKIE)?.value;
  const palette = isPalette(colours) ? colours : DEFAULT_PALETTE;
  return (
    <html lang={lang} dir={dirFor(lang)} data-appearance={appearance} data-palette={palette} className={`${font.className} ${font.variable} ${head.variable} ${mono.variable}`}>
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
