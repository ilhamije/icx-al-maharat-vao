import type { MetadataRoute } from "next";
import { THEME_COLOR } from "../lib/appearance";

// What a phone needs to put the Virtual Office on its home screen and open it without the browser's bars. The icons are the sidebar's hexagon
// (app/icon.svg) as PNG; iPhones take app/apple-icon.png instead. The manifest is one file for everybody, so it carries the default (dark) look.
export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/",
    name: "Virtual Office",
    short_name: "Virtual Office",
    start_url: "/",
    scope: "/",
    display: "standalone",
    background_color: THEME_COLOR.dark,
    theme_color: THEME_COLOR.dark,
    icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" }, // Android crops it to its own shape
    ],
  };
}
