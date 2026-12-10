"use client";

import { OnboardForm } from "@/components/team/onboard-form";
import { BackLink } from "@/components/team/team-ui";

export function NewRestaurant() {
  return (
    <main className="mx-auto w-full max-w-2xl px-4 py-8 sm:px-6">
      <BackLink href="/team">Back</BackLink>
      <p className="mt-6 text-xs font-bold tracking-[0.18em] text-accent-text uppercase">New restaurant</p>
      <h1 className="mt-2 mb-6 text-3xl font-extrabold tracking-[-0.03em]">Onboard a restaurant</h1>
      <OnboardForm />
    </main>
  );
}
