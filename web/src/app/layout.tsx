import type { Metadata } from "next";
import { JetBrains_Mono, Space_Grotesk } from "next/font/google";
import { AppProvider } from "@/components/AppShell";
import "./globals.css";

const grotesk = Space_Grotesk({ subsets: ["latin"], variable: "--font-grotesk", display: "swap" });
const jbmono = JetBrains_Mono({ subsets: ["latin"], variable: "--font-jbmono", display: "swap" });

export const metadata: Metadata = {
  title: "InferenceOps Console",
  description: "Real-time LLM inference observability: services, throughput, GPUs and alerts.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR" className={`${grotesk.variable} ${jbmono.variable}`} suppressHydrationWarning>
      <body className="min-h-screen"><AppProvider>{children}</AppProvider></body>
    </html>
  );
}
