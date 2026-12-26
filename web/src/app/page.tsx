import type { Metadata } from "next";

import { CapabilityMarquee, Problem } from "@/components/landing/capabilities";
import { DashboardPreview } from "@/components/landing/dashboard-preview";
import { Features } from "@/components/landing/features";
import { LandingFooter } from "@/components/landing/footer";
import { Hero } from "@/components/landing/hero";
import { HowItWorks } from "@/components/landing/how-it-works";
import { IntroProvider } from "@/components/landing/intro";
import { LandingNav } from "@/components/landing/nav";
import { Story } from "@/components/landing/story";
import { Faq, TrialBand } from "@/components/landing/trial-faq";
import { Verticals } from "@/components/landing/verticals";
import { WarmBackend } from "@/components/warm-backend";
import { FAQS } from "@/lib/faqs";
import { HOME_DESCRIPTION, SHARE_DESCRIPTION, SHARE_TITLE, SITE_NAME, SITE_URL, SLOGAN, TAGLINE, jsonLd } from "@/lib/seo";
import { CONTACTS, SIGNUP_URL } from "@/lib/site";

export const metadata: Metadata = {
  alternates: { canonical: "/" },
  openGraph: { url: "/", title: SHARE_TITLE, description: SHARE_DESCRIPTION, siteName: SITE_NAME, type: "website", locale: "en_IN" },
};

const ORG_ID = `${SITE_URL}/#organization`;

/**
 * What Sarthi is, for search engines and answer engines (Google, ChatGPT, Perplexity, Gemini): who makes it, what it
 * does, who it's for, how to reach us, and the FAQ on this page. Only what the page itself says.
 */
const STRUCTURED_DATA = {
  "@context": "https://schema.org",
  "@graph": [
    {
      "@type": "Organization",
      "@id": ORG_ID,
      name: SITE_NAME,
      alternateName: ["Sarthi AI", "Sarthi"],
      url: SITE_URL,
      logo: { "@type": "ImageObject", url: `${SITE_URL}/brand/sarthi-icon.png`, width: 1024, height: 1024 },
      description: HOME_DESCRIPTION,
      slogan: SLOGAN,
      areaServed: { "@type": "Country", name: "India" },
      founder: CONTACTS.map((c) => ({ "@type": "Person", name: c.name })),
      contactPoint: CONTACTS.map((c) => ({
        "@type": "ContactPoint",
        name: c.name,
        telephone: c.tel.replace(/^tel:/, ""),
        contactType: "sales",
        areaServed: "IN",
        availableLanguage: ["English", "Hindi"],
      })),
    },
    {
      "@type": "WebSite",
      "@id": `${SITE_URL}/#website`,
      url: SITE_URL,
      name: SITE_NAME,
      description: TAGLINE,
      inLanguage: "en-IN",
      publisher: { "@id": ORG_ID },
    },
    {
      "@type": "SoftwareApplication",
      "@id": `${SITE_URL}/#product`,
      name: SITE_NAME,
      url: SITE_URL,
      description:
        "An AI phone agent that answers every call to a restaurant, café or pharmacy, takes the order in Hindi, English or Hinglish, reads it back, and sends the customer the bill on WhatsApp. Orders go straight into Petpooja.",
      applicationCategory: "BusinessApplication",
      applicationSubCategory: "AI voice agent for phone orders",
      operatingSystem: "Web",
      inLanguage: ["en-IN", "hi-IN"],
      audience: { "@type": "BusinessAudience", audienceType: "Restaurants, cafés and pharmacies" },
      featureList: [
        "Answers every phone call, even at peak hour",
        "Speaks Hindi, English and Hinglish",
        "Knows the menu, sizes and add-ons, and reads the order back",
        "Sends the customer their bill on WhatsApp",
        "Orders straight into Petpooja",
        "Owner dashboard for the menu, orders and call transcripts",
      ],
      offers: {
        "@type": "Offer",
        name: "14-day free trial",
        price: "0",
        priceCurrency: "INR",
        url: `${SITE_URL}${SIGNUP_URL}`,
      },
      provider: { "@id": ORG_ID },
    },
    {
      "@type": "FAQPage",
      "@id": `${SITE_URL}/#faq`,
      mainEntity: FAQS.map((f) => ({ "@type": "Question", name: f.q, acceptedAnswer: { "@type": "Answer", text: f.a } })),
    },
  ],
};

/**
 * The Sarthi AI landing page, in the brand's charcoal and saffron (docs/brand). The demo stores that used
 * to fill this page now sit in the footer under "See it live".
 */
export default function Home() {
  return (
    <IntroProvider>
      <div className="flex flex-1 flex-col overflow-x-clip bg-ivory font-brand text-ink selection:bg-saffron selection:text-charcoal">
        <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: jsonLd(STRUCTURED_DATA) }} />
        <WarmBackend />
        <LandingNav />
        <main>
          <Hero />
          <CapabilityMarquee />
          <Problem />
          <HowItWorks />
          <Features />
          <DashboardPreview />
          <Verticals />
          <Story />
          <TrialBand />
          <Faq />
        </main>
        <LandingFooter />
      </div>
    </IntroProvider>
  );
}
