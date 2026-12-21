"use client";

import { useCallback, useState } from "react";

/**
 * State kept in the page's address (?tab=board&log_day=2026-12-21), so a refresh, or a link someone shares, opens
 * the same tab with the same filters. The default value is left out of the address to keep it short.
 *
 * `allowed` lists the values a key may take: anything else in the address (an old link, a typo) is ignored.
 */
export function useUrlState<T extends string | number | null>(
  key: string,
  fallback: T,
  allowed?: readonly T[] | ((raw: string) => T | undefined)
) {
  const [value, setValue] = useState<T>(() => {
    const raw = readParam(key);
    if (raw === null) return fallback;
    const parsed = parse(raw, fallback, allowed);
    return parsed === undefined ? fallback : parsed;
  });

  const set = useCallback(
    (next: T | ((prev: T) => T)) => {
      setValue((prev) => {
        const v = typeof next === "function" ? (next as (p: T) => T)(prev) : next;
        writeParam(key, v === fallback || v === null ? null : String(v));
        return v;
      });
    },
    [key, fallback]
  );
  return [value, set] as const;
}

function parse<T extends string | number | null>(
  raw: string,
  fallback: T,
  allowed?: readonly T[] | ((raw: string) => T | undefined)
): T | undefined {
  if (typeof allowed === "function") return allowed(raw);
  const value = (typeof fallback === "number" ? Number(raw) : raw) as T;
  if (typeof value === "number" && !Number.isFinite(value)) return undefined;
  if (allowed && !allowed.includes(value)) return undefined;
  return value;
}

function readParam(key: string): string | null {
  if (typeof window === "undefined") return null;
  return new URLSearchParams(window.location.search).get(key);
}

function writeParam(key: string, value: string | null) {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  if (value === null || value === "") url.searchParams.delete(key);
  else url.searchParams.set(key, value);
  // replaceState, not pushState: changing a filter isn't a page the Back button should step through.
  window.history.replaceState(window.history.state, "", url);
}
