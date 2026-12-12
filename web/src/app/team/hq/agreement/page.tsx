import { AdminOnly } from "@/components/team/admin-only";
import { TeamShell } from "@/components/team/team-shell";
import { TemplateEditor } from "@/components/team/template-editor";

export const metadata = { title: "Agreement template · Sarthi HQ" };

export default function AgreementTemplatePage() {
  return (
    <TeamShell>
      <AdminOnly>
        <TemplateEditor />
      </AdminOnly>
    </TeamShell>
  );
}
