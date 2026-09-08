import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";
import { TopBar } from "@/components/header/TopBar";
import { Providers } from "./providers";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Labrynn",
  description: "An autonomous research environment for data scientists and analytical researchers.",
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
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased dark`}
      suppressHydrationWarning
    >
      <body
        className="h-full w-full flex flex-col overflow-hidden bg-[#0c0d10] text-[#f0f1f4]"
        suppressHydrationWarning
      >
        <Providers>
          <TopBar />
          <div className="flex-1 min-h-0 overflow-y-auto">
            {children}
          </div>
        </Providers>
      </body>
    </html>
  );
}
