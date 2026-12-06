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

/**
 * The Sarthi AI landing page, in the brand's charcoal and saffron (docs/brand). The demo stores that used
 * to fill this page now sit in the footer under "See it live".
 */
export default function Home() {
  return (
    <IntroProvider>
      <div className="flex flex-1 flex-col overflow-x-clip bg-ivory font-brand text-ink selection:bg-saffron selection:text-charcoal">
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
