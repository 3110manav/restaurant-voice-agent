import { Suspense } from "react";

import { RestaurantDetail } from "@/components/team/restaurant-detail";
import { TeamShell } from "@/components/team/team-shell";
import { Skeleton } from "@/components/ui/skeleton";

export const metadata = { title: "Restaurant · Sarthi team" };

export default function RestaurantPage({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense fallback={<Skeleton className="m-6 h-64" />}>
      <Detail params={params} />
    </Suspense>
  );
}

async function Detail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <TeamShell>
      <RestaurantDetail key={id} id={id} />
    </TeamShell>
  );
}
