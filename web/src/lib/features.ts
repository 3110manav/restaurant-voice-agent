/**
 * What the guest pages (/r/<slug>) show. For now they show the menu only: everything else is hidden, not
 * removed, and comes back by flipping these to true.
 *
 * - agent: "Talk to Arjun", the chat, the voice call and the Groq / Sarvam voice switch.
 * - ordering: the add buttons, the order panel, sending rounds to the kitchen and the bill. (Kept off with the
 *   agent, because a delivery store's order is placed by talking to the agent.)
 */
export const GUEST_FEATURES = {
  agent: false,
  ordering: false,
} as const;

/**
 * What the owner console shows. The guest page link (the restaurant list and the console's sidebar) is hidden for
 * now: phone orders are the product, and the guest page shows the menu only. Flip to true to bring it back.
 */
export const OWNER_FEATURES = {
  guestPageLink: false,
} as const;
