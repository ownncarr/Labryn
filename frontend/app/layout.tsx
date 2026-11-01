import type { Metadata, Viewport } from "next";
import "./globals.css";
import { TopBar } from "@/components/header/TopBar";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: "Labrynn",
  description: "An autonomous research environment for data scientists and analytical researchers.",
};

// Tints the browser's own chrome to match the app instead of leaving a bright
// strip above a dark product. `colorScheme` also makes native widgets — the
// scrollbars, form controls and the tab strip on supporting browsers — render
// in their dark variants rather than default light.
export const viewport: Viewport = {
  themeColor: "#0c0c0d",
  colorScheme: "dark",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    // suppressHydrationWarning: browser extensions (password managers, screen
    // recorders such as Scribe, translation tools) inject attributes onto <html>
    // and <body> before React hydrates, producing a mismatch we neither cause
    // nor can prevent. This suppresses the warning for these two elements only —
    // it does not apply to the tree below, so genuine mismatches still surface.
    <html
      lang="en"
      className="h-full antialiased dark"
      suppressHydrationWarning
    >
      <body
        className="h-full w-full flex flex-col overflow-hidden bg-[var(--bg-base)] text-[var(--text-primary)]"
        suppressHydrationWarning
      >
        <Providers>
          <TopBar />
          <div className="min-h-0 min-w-0 flex-1 overflow-y-auto overflow-x-hidden">
            {children}
          </div>
        </Providers>
      </body>
    </html>
  );
}
