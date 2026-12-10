"use client";

import { BackLink, Notice } from "@/components/team/team-ui";
import { useTeam } from "@/components/team/team-shell";

/** HQ pages: a field agent who opens one by its address sees why, not an error from the API. */
export function AdminOnly({ children }: { children: React.ReactNode }) {
  const { member } = useTeam();
  if (member.role === "admin") return <>{children}</>;
  return (
    <main className="mx-auto flex w-full max-w-2xl flex-col gap-4 px-4 py-8">
      <BackLink href="/team">Your restaurants</BackLink>
      <Notice>This page is for Sarthi HQ admins.</Notice>
    </main>
  );
}
