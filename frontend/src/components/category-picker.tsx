"use client";

import { RefreshCw } from "lucide-react";
import { useState } from "react";
import { useApi } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Label, Select } from "@/components/ui/input";
import { api, qs, type Category } from "@/lib/api";

/**
 * Two-level Amazon.in category picker (category → subcategory) backed by the stored category tree.
 * Levels that have not been fetched yet can be loaded from the provider with one click.
 */
export function CategoryPicker({ source, value, onChange }: {
  source: string;
  value: { rootId: string; childId: string };
  onChange: (v: { rootId: string; childId: string }) => void;
}) {
  const roots = useApi(() => api<Category[]>(`/categories${qs({ source })}`), [source]);
  const children = useApi(
    () => (value.rootId ? api<Category[]>(`/categories${qs({ source, parent_id: value.rootId })}`) : Promise.resolve([] as Category[])),
    [source, value.rootId],
  );
  const [loading, setLoading] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function load(parentId: string | null) {
    setLoading(parentId ?? "root"); setError(null);
    try {
      await api<Category[]>("/categories/load", { method: "POST", body: JSON.stringify({ source, parent_id: parentId }) });
      if (parentId) children.reload(); else roots.reload();
    } catch (e) { setError((e as Error).message); } finally { setLoading(null); }
  }

  const root = roots.data?.find((c) => c.external_id === value.rootId);

  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      <div>
        <Label>Amazon.in category</Label>
        {roots.data && roots.data.length === 0 ? (
          <Button type="button" variant="outline" className="w-full" disabled={loading !== null} onClick={() => load(null)}>
            <RefreshCw className="h-4 w-4" />{loading ? "Loading…" : "Load category list"}
          </Button>
        ) : (
          <Select value={value.rootId} onChange={(e) => onChange({ rootId: e.target.value, childId: "" })}>
            <option value="">Any (use the starting categories)</option>
            {roots.data?.map((c) => <option key={c.external_id} value={c.external_id}>{c.name}</option>)}
          </Select>
        )}
      </div>
      <div>
        <Label>Subcategory</Label>
        {value.rootId && root?.has_children && children.data && children.data.length === 0 ? (
          <Button type="button" variant="outline" className="w-full" disabled={loading !== null} onClick={() => load(value.rootId)}>
            <RefreshCw className="h-4 w-4" />{loading ? "Loading…" : `Load subcategories of ${root.name}`}
          </Button>
        ) : (
          <Select value={value.childId} disabled={!value.rootId} onChange={(e) => onChange({ ...value, childId: e.target.value })}>
            <option value="">{value.rootId ? "All of this category" : "Pick a category first"}</option>
            {children.data?.map((c) => (
              <option key={c.external_id} value={c.external_id}>{c.name}{c.product_count ? ` (${c.product_count.toLocaleString("en-IN")} products)` : ""}</option>
            ))}
          </Select>
        )}
      </div>
      {error && <p className="text-xs text-red-700 sm:col-span-2">{error}</p>}
    </div>
  );
}
