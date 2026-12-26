/**
 * The landing page's FAQ: shown on the page (components/landing/trial-faq.tsx) and given to search and answer engines as
 * FAQPage structured data (app/page.tsx). One list, so the two always say the same thing.
 */
import { CONTACTS, CONTACT_NAMES } from "@/lib/site";

export interface Faq {
  q: string;
  a: string;
}

export const FAQS: Faq[] = [
  {
    q: "What is Sarthi Voice AI?",
    a: "Sarthi Voice AI is an AI phone agent for restaurants, cafés and pharmacies in India. It answers every call on your number, takes the order in Hindi, English or Hinglish, reads it back, and sends the customer their bill on WhatsApp.",
  },
  {
    q: "Does Sarthi replace my staff?",
    a: "No. Sarthi takes the phone calls so your team can focus on the guests in front of them, and on the cooking.",
  },
  {
    q: "Which languages does it speak?",
    a: "Hindi, English and the mix of both that most callers use. Sarthi follows the caller's language through the call.",
  },
  {
    q: "How does Sarthi learn my menu?",
    a: "Share your menu as a photo, PDF or spreadsheet and we set it up. You can change prices, descriptions and what's available any time from your dashboard, and Sarthi uses the update on the next call.",
  },
  {
    q: "Where do I see the orders?",
    a: "Every order and call transcript is on your Sarthi dashboard. Orders also go straight into Petpooja, and you can switch on WhatsApp order updates to get each new order on your phone.",
  },
  {
    q: "Does it work with my POS?",
    a: "Yes, if you use Petpooja: orders go straight into it, so nobody types them in twice. With any other setup, every order reaches you on WhatsApp.",
  },
  {
    q: "What does it cost?",
    a: `We're offering a 14-day free trial. After that, talk to ${CONTACT_NAMES} and we'll find a plan that fits your business.`,
  },
  {
    q: "How do I get started?",
    a: `Create your account, or call ${CONTACTS.map((c) => `${c.firstName} on ${c.phoneDisplay}`).join(" or ")} for a quick live demo on your own menu.`,
  },
];
