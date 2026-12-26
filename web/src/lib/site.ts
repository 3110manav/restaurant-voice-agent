/** Links and contact details for the Sarthi Voice AI landing page (copy follows docs/brand/README.md). */

export interface Contact {
  /** Full name, for contact cards and the footer. */
  name: string;
  /** First name, for sentences ("Call Rutvij or Manav"). */
  firstName: string;
  phoneDisplay: string;
  tel: string;
  whatsapp: string;
}

function contact(name: string, digits: string, phoneDisplay: string): Contact {
  const firstName = name.split(" ")[0];
  const greeting = `Hi ${firstName}, I'd like a live demo of Sarthi Voice AI.`;
  return { name, firstName, phoneDisplay, tel: `tel:+${digits}`, whatsapp: `https://wa.me/${digits}?text=${encodeURIComponent(greeting)}` };
}

/** The people to call for a live demo: the brand's call to action. */
export const CONTACTS: Contact[] = [
  contact("Rutvij Doshi", "918976448886", "+91 89764 48886"),
  contact("Manav Doshi", "918369993750", "+91 83699 93750"),
];

/** Our own inbox, also shown on our WhatsApp numbers' profiles. */
export const CONTACT_EMAIL = "founders@sarthivoice.in";

/** The first contact, behind the hero's "Book a live demo". */
export const FOUNDER = CONTACTS[0];

/** "Rutvij or Manav", for sentences. */
export const CONTACT_NAMES = CONTACTS.map((c) => c.firstName).join(" or ");

/** The owner console: logging in, and opening straight on "Create your account". */
export const DASHBOARD_URL = "/owner";
export const SIGNUP_URL = "/owner?mode=signup";

export const NAV_LINKS = [
  { href: "#how-it-works", label: "How it works" },
  { href: "#features", label: "Features" },
  { href: "#dashboard", label: "Dashboard" },
  { href: "#faq", label: "FAQ" },
];
