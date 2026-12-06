import type { Metadata } from "next";
import { Geist, Geist_Mono, Inter } from "next/font/google";
import "./globals.css";

import { TooltipProvider } from "@/components/ui/tooltip";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

// The Sarthi AI brand font (docs/brand). Exposed as `font-brand`; the app screens keep Geist.
const inter = Inter({
  variable: "--font-inter",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Sarthi AI · AI voice agents for MSMEs",
  description:
    "Sarthi AI answers every phone order for restaurants, cafés and pharmacies, in Hindi or English, and sends it to you on WhatsApp.",
  openGraph: {
    title: "Sarthi AI · Every phone order, answered.",
    description:
      "An AI phone agent that answers every call, takes the order and sends it to you on WhatsApp. Your business, in the right direction.",
    siteName: "Sarthi AI",
    type: "website",
  },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} ${inter.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col">
        <TooltipProvider>{children}</TooltipProvider>
      </body>
    </html>
  );
}
