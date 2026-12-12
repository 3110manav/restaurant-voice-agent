import { NewRestaurant } from "@/components/team/new-restaurant";
import { TeamShell } from "@/components/team/team-shell";

export const metadata = { title: "Onboard a restaurant · Sarthi team" };

export default function NewRestaurantPage() {
  return (
    <TeamShell>
      <NewRestaurant />
    </TeamShell>
  );
}
