import type { Metadata } from "next";
import "@fontsource-variable/manrope";
import "@fontsource-variable/work-sans";
import "@fontsource-variable/material-symbols-outlined";
import "./globals.css";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: "inhouse",
  description: "Study with your own documents.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="bg-background font-body text-on-background selection:bg-primary-fixed">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
