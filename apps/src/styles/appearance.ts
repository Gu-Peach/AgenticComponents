import { useSyncExternalStore } from "react";

function subscribe(update: () => void) {
  window.addEventListener("ac-theme", update);
  return () => window.removeEventListener("ac-theme", update);
}
const current = () =>
  document.documentElement.dataset.theme === "light" ? "light" : "dark";
export function useTheme() {
  return useSyncExternalStore(subscribe, current, () => "dark");
}
export function switchTheme() {
  const theme = current() === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = theme;
  try {
    window.localStorage.setItem("ac-theme", theme);
  } catch {
    /* Session-only preference. */
  }
  window.dispatchEvent(new Event("ac-theme"));
}
export function themeColor(name: string, fallback: string) {
  if (typeof document === "undefined") return fallback;
  return (
    getComputedStyle(document.documentElement)
      .getPropertyValue("--" + name)
      .trim() || fallback
  );
}

const table = new Map<string, ReturnType<typeof colorsFor>>();
function colorsFor(mode: string) {
  return {
    mode,
    bg: themeColor("scene-bg", "#171e26"),
    ground: themeColor("ground", "#202b35"),
    major: themeColor("grid-major", "#455968"),
    minor: themeColor("grid-minor", "#34424f"),
    port: themeColor("interface", "#69d6df"),
    selected: themeColor("selection", "#b49aff"),
    process: themeColor("process", "#ff8a00"),
    outline: themeColor("process-outline", "#172533"),
  };
}

export function usePalette() {
  const mode = useTheme();
  if (typeof document === "undefined") return colorsFor(mode);
  if (!table.has(mode)) table.set(mode, colorsFor(mode));
  return table.get(mode)!;
}
