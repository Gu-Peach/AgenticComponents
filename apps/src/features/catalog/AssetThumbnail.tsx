import { useEffect, useRef, useState } from "react";
import type { CatalogEntry } from "@/contracts/catalog";
import { DeviceIcon } from "@/components/ui/DeviceIcon";

/** Only render visible cells. The thumbnails share one offscreen renderer. */
export function AssetThumbnail({ entry }: { entry: CatalogEntry }) {
  const ref = useRef<HTMLSpanElement>(null);
  const [url, setURL] = useState("");
  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    let live = true;
    const watcher = new IntersectionObserver((records) => {
      if (records.some((r) => r.isIntersecting)) {
        watcher.disconnect();
        void import("./thumbnail")
          .then((m) => m.thumbnail(entry, () => live))
          .then((url) => {
            if (live && url) setURL(url);
          })
          .catch(() => {
            /* Keep the device icon on a failed preview. */
          });
      }
    });
    watcher.observe(node);
    return () => {
      live = false;
      watcher.disconnect();
    };
  }, [entry]);
  return (
    <span className="thumb" ref={ref}>
      {url ? (
        <i aria-hidden style={{ backgroundImage: "url(" + url + ")" }} />
      ) : (
        <DeviceIcon type={entry.deviceType} size={28} />
      )}
    </span>
  );
}
