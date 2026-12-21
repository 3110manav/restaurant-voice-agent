import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono, Inter } from "next/font/google";
import "./globals.css";

import { TooltipProvider } from "@/components/ui/tooltip";
import {
  BRAND,
  HOME_DESCRIPTION,
  HOME_TITLE,
  KEYWORDS,
  SHARE_DESCRIPTION,
  SHARE_TITLE,
  SITE_NAME,
  SITE_URL,
} from "@/lib/seo";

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

// Every page inherits this; the landing page adds its canonical address and structured data (app/page.tsx). The
// link-preview image is app/opengraph-image.jpg, a plain static file (WhatsApp skips generated images it can't cache):
// WhatsApp, LinkedIn and X show it with the title and description. It was rendered by the generator removed in the
// og-image-static branch (see git history of app/opengraph-image.tsx); keep it 1200×630 and well under 300 KB.
export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: HOME_TITLE,
  description: HOME_DESCRIPTION,
  applicationName: SITE_NAME,
  keywords: KEYWORDS,
  authors: [{ name: SITE_NAME, url: SITE_URL }],
  creator: SITE_NAME,
  publisher: SITE_NAME,
  category: "business",
  openGraph: {
    title: SHARE_TITLE,
    description: SHARE_DESCRIPTION,
    siteName: SITE_NAME,
    type: "website",
    locale: "en_IN",
  },
  twitter: {
    card: "summary_large_image",
    title: SHARE_TITLE,
    description: SHARE_DESCRIPTION,
  },
  robots: {
    index: true,
    follow: true,
    googleBot: { index: true, follow: true, "max-image-preview": "large", "max-snippet": -1, "max-video-preview": -1 },
  },
  appleWebApp: { title: SITE_NAME, statusBarStyle: "black-translucent" },
  formatDetection: { telephone: false, email: false, address: false },
  // Google Search Console's "HTML tag" check, when the site is verified that way instead of by DNS.
  ...(process.env.NEXT_PUBLIC_GOOGLE_SITE_VERIFICATION
    ? { verification: { google: process.env.NEXT_PUBLIC_GOOGLE_SITE_VERIFICATION } }
    : {}),
};

export const viewport: Viewport = {
  themeColor: BRAND.charcoal,
  viewportFit: "cover", // lets the owner dashboard's bottom bar sit above an iPhone's home indicator
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en-IN"
      className={`${geistSans.variable} ${geistMono.variable} ${inter.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col">
        <TooltipProvider>{children}</TooltipProvider>
      </body>
    </html>
  );
}
