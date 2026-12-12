import { AdminOnly } from "@/components/team/admin-only";
import { MembersPage } from "@/components/team/members-page";
import { TeamShell } from "@/components/team/team-shell";

export const metadata = { title: "Team · Sarthi HQ" };

export default function TeamMembersPage() {
  return (
    <TeamShell>
      <AdminOnly>
        <MembersPage />
      </AdminOnly>
    </TeamShell>
  );
}
