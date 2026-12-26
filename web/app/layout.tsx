import type { Metadata } from "next";
import { RegisterSW } from "@/components/RegisterSW";
import "./globals.css";

export const metadata: Metadata = {
  title: "BachatBol",
  description: "See what is safe to spend today, then ask before you buy.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        <link rel="stylesheet" href="/fonts/fonts.css" />
        <link rel="preload" href="/fonts/anek-latin.woff2" as="font" type="font/woff2" crossOrigin="" />
        <link rel="manifest" href="/manifest.webmanifest" />
      </head>
      <body>
        <RegisterSW />
        {children}
      </body>
    </html>
  );
}
