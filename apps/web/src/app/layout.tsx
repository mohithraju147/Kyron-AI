import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AI IDE — Intelligent Code Assistant",
  description: "Production-grade AI-powered IDE assistant",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
