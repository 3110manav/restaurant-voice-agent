import type { Metadata } from "next";

import { LegalContact, LegalList, LegalPage, LegalSection } from "@/components/legal/legal-page";

export const metadata: Metadata = {
  title: "Privacy Policy · Sarthi Voice AI",
  description: "What Sarthi Voice AI collects when a guest orders by phone or WhatsApp, why, who sees it, and how to ask us to delete it.",
  alternates: { canonical: "/privacy" },
};

export default function PrivacyPage() {
  return (
    <LegalPage
      title="Privacy Policy"
      updated="26 December 2026"
      intro="Sarthi Voice AI (“Sarthi AI”, “Sarthi”, “we”, “us”) gives restaurants, kirana stores and pharmacies an AI agent that answers their phone orders and messages guests on WhatsApp. This page explains what personal information we handle, why, and what you can ask us to do with it. It applies to guests who order through a business that uses Sarthi, and to the owners and staff who use the Sarthi dashboard."
    >
      <LegalSection title="Who we are">
        <p>
          Sarthi Voice AI is the brand name of our AI phone-ordering service, and this website, sarthivoice.in, is its
          official website. “Sarthi AI” and “Sarthi” are shorter names for the same service. Sarthi Voice AI is also the
          name we use on WhatsApp when we message guests for the businesses we work with.
        </p>
      </LegalSection>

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
              <strong>Pharmacy orders:</strong> the medicines you ask for and, if the pharmacy needs it, the photo of your
              prescription that you send on WhatsApp. We pass the photo to the pharmacy so its pharmacist can check it.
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

      <LegalSection title="WhatsApp messages from Sarthi Voice AI">
        <LegalList
          items={[
            "We message you only about your own order or request: when you order by phone or WhatsApp, ask for a call back, or write to us first.",
            "The messages are your order summary and bill, updates such as accepted, ready, on its way, delivered or cancelled, and replies to your questions. After a delivery we may ask how it went.",
            "We do not send promotional messages, and we do not sell or rent phone numbers or share them for anyone’s marketing.",
            "We will never ask you on WhatsApp for a card number, PIN, password or one-time code.",
            "To stop these messages, tell the business, contact us using the details below, or block the number in WhatsApp.",
          ]}
        />
        <p>
          Messages travel over the WhatsApp Business Platform, which is run by Meta. Meta handles them under its own terms and
          the{" "}
          <a href="https://www.whatsapp.com/legal/privacy-policy" target="_blank" rel="noopener noreferrer" className="underline decoration-saffron-deep underline-offset-2">
            WhatsApp Privacy Policy
          </a>
          .
        </p>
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

      <LegalSection title="How to ask us to delete your information">
        <p>
          Email us with the subject “Delete my data”, or call or message us using the details below, and tell us the phone
          number you ordered from. Once we have confirmed the number is yours, we delete or anonymise your information and
          tell you when it is done. If the law requires us to keep something, we will tell you what and why.
        </p>
      </LegalSection>

      <LegalSection title="How we protect it">
        <p>
          Connections to our website and dashboard use encryption. Businesses sign in to see their own data. Access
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
