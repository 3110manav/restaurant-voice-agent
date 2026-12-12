import type { Metadata } from "next";

export const metadata: Metadata = { title: "Sarthi team", robots: { index: false, follow: false } };

// Each page wraps itself in <TeamShell> (sign-in and the team check), like /owner's pages do: a layout that held
// its pages back until sign-in would hide them from Next's prerender checks.
export default function TeamLayout({ children }: { children: React.ReactNode }) {
  return children;
}
