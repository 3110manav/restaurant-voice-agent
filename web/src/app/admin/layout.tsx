import type { Metadata } from "next";

export const metadata: Metadata = { title: "Sarthi admin", robots: { index: false, follow: false } };

// Only here to keep the admin pages (client components, which can't export metadata) out of search.
export default function AdminLayout({ children }: { children: React.ReactNode }) {
  return children;
}
