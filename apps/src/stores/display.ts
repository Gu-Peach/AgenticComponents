import { create } from "zustand";
export type View = "scene" | "process" | "st";
export type Source = {
  name: string;
  language: "python" | "typescript" | "st";
  text: string;
  hash: string;
  version: string;
  line?: number;
  owner: string;
};
interface Display {
  version: "existing" | "generated";
  fitAllToken?: number;
  camera: "oblique" | "top" | "side";
  left: "assets" | "bom";
  right: "device" | "agent";
  view: View;
  full: boolean;
  script: Source | null;
  scriptPinned: boolean;
  sidebarFocus?: string;
  focusNode?: string;
}
export const useDisplay = create<Display>(() => ({
  camera: "oblique",
  version: "existing",
  left: "assets",
  right: "device",
  view: "scene",
  full: false,
  script: null,
  scriptPinned: false,
}));

export function jumpSection(id: string) {
  useDisplay.setState({ right: "device", sidebarFocus: id });
  requestAnimationFrame(() => {
    const target = document.getElementById(id);
    if (!target) return;
    for (let el: HTMLElement | null = target; el; el = el.parentElement)
      if (el instanceof HTMLDetailsElement) el.open = true;
    target.scrollIntoView({ block: "nearest" });
  });
}
