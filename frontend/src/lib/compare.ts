"use client";

import { useSyncExternalStore } from "react";

// Products picked for side-by-side comparison, kept in localStorage so the choice survives navigation.
const KEY = "aoi-compare-ids";
const MAX = 4;
const listeners = new Set<() => void>();
const EMPTY: number[] = [];
let cache: { raw: string | null; ids: number[] } = { raw: null, ids: EMPTY };

function read(): number[] {
  const raw = window.localStorage.getItem(KEY);
  if (raw !== cache.raw) {
    try {
      cache = { raw, ids: raw ? (JSON.parse(raw) as number[]).slice(0, MAX) : EMPTY };
    } catch {
      cache = { raw, ids: EMPTY };
    }
  }
  return cache.ids;
}

function write(ids: number[]) {
  window.localStorage.setItem(KEY, JSON.stringify(ids.slice(0, MAX)));
  listeners.forEach((l) => l());
}

export function useCompare() {
  const ids = useSyncExternalStore(
    (cb) => { listeners.add(cb); return () => listeners.delete(cb); },
    read,
    () => EMPTY,
  );
  return {
    ids,
    max: MAX,
    has: (id: number) => ids.includes(id),
    toggle: (id: number) => write(ids.includes(id) ? ids.filter((x) => x !== id) : ids.length >= MAX ? ids : [...ids, id]),
    clear: () => write([]),
  };
}
