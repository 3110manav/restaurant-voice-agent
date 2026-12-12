import { Suspense } from "react";

import { AgreementPrint } from "@/components/owner/agreement-print";
import { Skeleton } from "@/components/ui/skeleton";

export const metadata = { title: "Agreement · Sarthi AI", robots: { index: false, follow: false } };

export default function AgreementPrintPage({ params }: { params: Promise<{ id: string; ndaId: string }> }) {
  return (
    <Suspense fallback={<Skeleton className="m-6 h-64" />}>
      <Printable params={params} />
    </Suspense>
  );
}

async function Printable({ params }: { params: Promise<{ id: string; ndaId: string }> }) {
  const { id, ndaId } = await params;
  return <AgreementPrint restaurantId={id} ndaId={ndaId} />;
}
