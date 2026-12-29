import type { CatalogEntry } from "@/contracts/catalog";
import { create } from "zustand";
import type { Transform } from "@/contracts/device";
import type { SnapCandidate } from "@/domain/spatial/snap";
export const useInteraction = create<{
  catalogDrag: CatalogEntry | null;
  mode: "translate" | "rotate";
  suppressClickUntil: number;
  snapEnabled: boolean;
  drag: { instanceId: string; transform: Transform } | null;
  candidate: SnapCandidate | null;
}>(() => ({
  catalogDrag: null,
  mode: "translate",
  suppressClickUntil: 0,
  snapEnabled: true,
  drag: null,
  candidate: null,
}));
