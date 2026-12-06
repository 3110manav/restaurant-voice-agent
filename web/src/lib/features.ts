/**
 * What the guest pages (/r/<slug>) show. For now they show the menu only: everything else is hidden, not
 * removed, and comes back by flipping these to true.
 *
 * - agent: "Talk to Kabir", the chat, the voice call and the Groq / Sarvam voice switch.
 * - ordering: the add buttons, the order panel, sending rounds to the kitchen and the bill. (Kept off with the
 *   agent, because a delivery store's order is placed by talking to the agent.)
 */
export const GUEST_FEATURES = {
  agent: false,
  ordering: false,
} as const;
