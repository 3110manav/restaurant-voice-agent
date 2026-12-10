import { NextRequest, NextResponse } from "next/server";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

// Render's free tier can take ~50s to wake from sleep; the default Vercel timeout would cut that off.
export const maxDuration = 60;

// Each call's order ID, seconds and cost, for /admin/calls. The admin key is passed through; the backend checks it.
export async function GET(request: NextRequest) {
  const params = new URLSearchParams();
  for (const name of ["day_from", "day_to"]) {
    const value = request.nextUrl.searchParams.get(name);
    if (value) params.set(name, value);
  }
  try {
    const backendResponse = await fetch(`${BACKEND_URL}/admin/call-costs?${params}`, {
      cache: "no-store",
      headers: { "X-Admin-Key": request.headers.get("x-admin-key") ?? "" },
    });
    const data = await backendResponse.json();
    return NextResponse.json(data, { status: backendResponse.status });
  } catch {
    return NextResponse.json({ detail: "Couldn't reach the Sarthi backend. Is it running?" }, { status: 502 });
  }
}
