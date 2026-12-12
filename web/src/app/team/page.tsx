import { TeamHome } from "@/components/team/team-home";
import { TeamShell } from "@/components/team/team-shell";

export default function TeamPage() {
  return (
    <TeamShell>
      <TeamHome />
    </TeamShell>
  );
}
