import type { Metadata } from "next";

import { LegalContact, LegalList, LegalPage, LegalSection } from "@/components/legal/legal-page";

export const metadata: Metadata = {
  title: "Privacy Policy · Sarthi AI",
  description: "What Sarthi AI collects when a guest orders by phone or WhatsApp, why, who sees it, and how to ask us to delete it.",
  alternates: { canonical: "/privacy" },
};

export default function PrivacyPage() {
  return (
    <LegalPage
      title="Privacy Policy"
      updated="9 December 2026"
      intro="Sarthi AI (“Sarthi”, “we”, “us”) gives restaurants, kirana stores and pharmacies an AI agent that answers their phone orders and messages guests on WhatsApp. This page explains what personal information we handle, why, and what you can ask us to do with it. It applies to guests who order through a business that uses Sarthi, and to the owners and staff who use the Sarthi dashboard."
    >
      <LegalSection title="Who is responsible for your information">
        <p>
          When you order from a business that uses Sarthi, that business decides what the order is for, and Sarthi handles
          the information on its behalf to run the call, the order and the messages. For the dashboard and our own
          website, Sarthi is responsible for the information directly.
        </p>
      </LegalSection>

      <LegalSection title="What we collect">
        <LegalList
          items={[
            <>
              <strong>When you order (guests):</strong> your phone number (from caller ID), your name if you give it, what you
              ordered and any note you add, the delivery address you say or type, whether you chose pickup or delivery,
              and a WhatsApp number if you give one for your bill.
            </>,
            <>
              <strong>What was said:</strong> a written transcript of the call or chat is saved so the business can check an
              order, and so we can fix mistakes. The voice platform that carries the call may also keep call audio under its
              own settings.
            </>,
            <>
              <strong>WhatsApp:</strong> the messages we send you about your order (the bill, accepted, ready, on its way,
              delivered or cancelled) and the replies you send back, such as “DONE” after you pay.
            </>,
            <>
              <strong>Payments:</strong> we do not take or store card or bank details. If a business takes payment by UPI,
              we show its UPI details in the bill and note your payment reference.
            </>,
            <>
              <strong>Owners and staff:</strong> your email address, your sign-in details (kept by our login provider, never
              in plain text), the business’s menu, opening hours and settings, and a log of what you do in the dashboard.
            </>,
            <>
              <strong>Technical data:</strong> basic logs (time, page or call, errors) to keep the service running and safe.
            </>,
          ]}
        />
      </LegalSection>

      <LegalSection title="Why we use it">
        <LegalList
          items={[
            "To take your order, read it back, and pass it to the business and its kitchen or point-of-sale system.",
            "To send you your bill and the updates on your order on WhatsApp.",
            "To let the business see its orders, calls, transcripts and support requests in the dashboard.",
            "To remember a returning guest’s name and address, so they don’t have to repeat them, and to recover an order if a call drops.",
            "To fix mistakes, keep the service secure and prevent misuse.",
          ]}
        />
        <p>We do not sell your personal information, and we do not use it to advertise to you.</p>
      </LegalSection>

      <LegalSection title="Who else sees it">
        <p>
          Only the people and services needed to do the above. The business you ordered from sees your order and its
          transcript. Sarthi staff can look at a business’s data only to help that business, and each such view is logged.
          We also use trusted providers to run the service:
        </p>
        <LegalList
          items={[
            "Hosting and database (our servers and our database, which is held in India).",
            "Speech and AI providers that turn a call into text, understand the order and speak the reply.",
            "Telephony and WhatsApp providers that carry calls and messages (Meta’s WhatsApp Business Platform).",
            "The business’s point-of-sale system, when the business has connected one, so the order reaches its kitchen.",
          ]}
        />
        <p>
          Some of these providers may process information outside India. We choose providers with proper safeguards and share
          only what is needed. We may also disclose information if the law requires it.
        </p>
      </LegalSection>

      <LegalSection title="How long we keep it">
        <p>
          We keep order, call and message records while the business uses Sarthi, so it can answer questions about past
          orders. Dashboard accounts are kept until the business closes them. When a business leaves Sarthi, or when you ask us
          to delete your information, we delete or anonymise it, unless the law requires us to keep it longer.
        </p>
      </LegalSection>

      <LegalSection title="Your choices and rights">
        <p>
          Under India’s Digital Personal Data Protection Act, 2023 and other applicable law, you can ask us to:
        </p>
        <LegalList
          items={[
            "tell you what personal information of yours we hold and how it is used;",
            "correct information that is wrong or out of date;",
            "delete your information, including your saved name and addresses and your WhatsApp messages;",
            "stop sending you WhatsApp messages about your orders, by telling the business or by contacting us;",
            "withdraw a consent you gave, or raise a complaint about how your information is handled.",
          ]}
        />
        <p>
          Contact us using the details below. We may ask you to confirm the phone number involved before we act, so that we
          do not give or delete the wrong person’s information.
        </p>
      </LegalSection>

      <LegalSection title="How we protect it">
        <p>
          Connections to our website and dashboard use encryption. Each business can see only its own data. Access
          credentials for a business’s connected systems are stored encrypted. No system is perfectly secure, but we limit who
          can reach your information and we review access.
        </p>
      </LegalSection>

      <LegalSection title="Children">
        <p>Sarthi is meant for people who are 18 or older. We do not knowingly collect information from children.</p>
      </LegalSection>

      <LegalSection title="Changes to this page">
        <p>
          If we change how we handle information, we will update this page and its date. For a major change, we will also tell
          the businesses that use Sarthi.
        </p>
      </LegalSection>

      <LegalContact />
    </LegalPage>
  );
}
