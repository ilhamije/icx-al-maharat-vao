import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Virtual Accountant Office",
    short_name: "VAO",
    start_url: "/",
    display: "standalone",
    background_color: "#f5f6f8",
    theme_color: "#1f3a5f",
    icons: [{ src: "/icon.svg", sizes: "any", type: "image/svg+xml", purpose: "any" }],
  };
}
