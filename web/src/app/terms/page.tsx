import type { Metadata } from "next";

import { LegalContact, LegalList, LegalPage, LegalSection } from "@/components/legal/legal-page";

export const metadata: Metadata = {
  title: "Terms of Service · Sarthi Voice AI",
  description: "The terms for using Sarthi Voice AI: the phone-ordering agent, the WhatsApp messages and the owner dashboard.",
  alternates: { canonical: "/terms" },
};

export default function TermsPage() {
  return (
    <LegalPage
      title="Terms of Service"
      updated="26 December 2026"
      intro="These terms apply when you use Sarthi Voice AI’s (“Sarthi AI”, “Sarthi”) website, owner dashboard, AI phone-ordering agent and WhatsApp messages (the “Service”). By creating an account or using the Service, you agree to them. If you use the Service for a business, you confirm you can agree on its behalf."
    >
      <LegalSection title="Who we are">
        <p>
          Sarthi Voice AI is the brand name of our AI phone-ordering service, and this website, sarthivoice.in, is its
          official website. “Sarthi AI” and “Sarthi” are shorter names for the same service. Sarthi Voice AI is also the
          name we use on WhatsApp when we message guests for the businesses we work with.
        </p>
      </LegalSection>

      <LegalSection title="What Sarthi does">
        <p>
          Sarthi gives a business an AI agent that answers its phone orders in Hindi or English, takes the order, and sends the
          bill and order updates to the guest on WhatsApp. It also gives the business a dashboard to manage its menu, orders,
          calls and support requests, and can connect to the business’s point-of-sale system.
        </p>
      </LegalSection>

      <LegalSection title="Accounts">
        <LegalList
          items={[
            "You must give accurate details and keep your login private. You are responsible for what happens under your account.",
            "Tell us at once if you think someone else has used your account.",
            "You must be 18 or older and able to enter a binding contract.",
          ]}
        />
      </LegalSection>

      <LegalSection title="Your responsibilities as a business">
        <LegalList
          items={[
            "Your menu, prices, taxes, opening hours and rules must be correct and kept up to date. The agent only knows what you give it, and what a connected point-of-sale system sends.",
            "You prepare, deliver and are responsible for every order, including food and product safety, licences (such as FSSAI or a pharmacy licence), prescriptions and legal sales. Sarthi does not make, deliver or sell any product.",
            "Payments, refunds and complaints between you and your guests are between you and them. Sarthi only passes on the order and the messages.",
            "You must have the right to contact your guests on WhatsApp about their orders, and you must follow WhatsApp’s and Meta’s business terms and policies.",
            "Do not use the Service to break the law, to send spam or misleading messages, to harass anyone, or to harm or overload the Service.",
          ]}
        />
      </LegalSection>

      <LegalSection title="WhatsApp messages to guests">
        <LegalList
          items={[
            "Guests get messages from Sarthi Voice AI about an order or request they made with a business that uses Sarthi: the order summary, the bill, updates on the order, and replies.",
            "These messages are part of the order. They are not advertising.",
            "A guest can stop them at any time by telling the business, contacting us, or blocking the number in WhatsApp. The order itself is not affected.",
            "The food or product is sold by the business named in the message, not by Sarthi Voice AI, WhatsApp or Meta.",
          ]}
        />
        <p>
          We use the WhatsApp Business Platform and follow the{" "}
          <a href="https://business.whatsapp.com/policy" target="_blank" rel="noopener noreferrer" className="underline decoration-saffron-deep underline-offset-2">
            WhatsApp Business Messaging Policy
          </a>
          . Sarthi Voice AI is an independent service. It is not owned or endorsed by WhatsApp or Meta.
        </p>
      </LegalSection>

      <LegalSection title="About the AI">
        <p>
          The agent is an AI and can mishear or misunderstand, especially on a noisy line. It reads the order back and asks for
          a yes before it places it, but you should check each order, and you should have a way to reach a guest if
          something looks wrong. Prices and totals come from your menu, not from what the AI says.
        </p>
      </LegalSection>

      <LegalSection title="Messages and third-party services">
        <p>
          The Service relies on third parties, such as telephony, WhatsApp, speech and AI providers, hosting and, if you
          connect it, your point-of-sale system. Their availability and rules can affect the Service. We do not control
          them, and we will work to keep things running, but we cannot promise they will never be interrupted.
        </p>
      </LegalSection>

      <LegalSection title="Fees">
        <p>
          Some features may be free during a trial or pilot. Fees, billing and any notice period for paid plans are as agreed
          with you in writing or on your order form. We will tell you before a price change takes effect.
        </p>
      </LegalSection>

      <LegalSection title="Your data">
        <p>
          You keep ownership of your menu, orders and guest information. You allow us to use them to provide the Service, as
          described in our <a href="/privacy" className="underline decoration-saffron-deep underline-offset-2">Privacy Policy</a>.
          You can ask us to export or delete your business’s data when you leave.
        </p>
      </LegalSection>

      <LegalSection title="Our rights">
        <p>
          Sarthi, its name, logo, software and the way the agent works belong to us. You get a limited right to use the
          Service for your own business while these terms apply. You may not copy, resell, reverse engineer or build a
          competing service from it.
        </p>
      </LegalSection>

      <LegalSection title="Pausing and ending">
        <p>
          You can stop using the Service at any time. We may pause or end access if you break these terms, if a provider
          stops supporting a feature, or if we need to for security or legal reasons. We will give notice where we reasonably
          can. After the Service ends, we handle your data as set out in the Privacy Policy.
        </p>
      </LegalSection>

      <LegalSection title="Limits on what we are responsible for">
        <p>
          The Service is provided “as is”. To the extent the law allows, Sarthi is not responsible for lost sales, lost
          profit or indirect loss, for problems with orders, food, products or deliveries, or for the acts of third-party
          services. Where we are responsible for a direct loss, our total responsibility is limited to the fees you paid us
          for the Service in the three months before the claim. Nothing here limits responsibility that the law does not allow
          us to limit.
        </p>
      </LegalSection>

      <LegalSection title="Changes">
        <p>
          We may update these terms as the Service changes. If the change is important, we will tell you before it applies.
          Using the Service after a change means you accept it.
        </p>
      </LegalSection>

      <LegalSection title="Governing law">
        <p>
          These terms are governed by the laws of India. Courts at Mumbai, Maharashtra have exclusive jurisdiction over any
          dispute, after we have first tried to resolve it with you in good faith.
        </p>
      </LegalSection>

      <LegalContact />
    </LegalPage>
  );
}
