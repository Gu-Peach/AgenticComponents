import { useState, useRef, useEffect, useMemo } from "react";
import {
  X,
  Pin,
  Search,
  ArrowDown,
  ArrowUp,
  FileCode2,
  Download,
} from "lucide-react";
import { useDisplay, type Source } from "@/stores/display";
import { download } from "@/services/BrowserProjectRepository";
import { currentOwner } from "@/services/programSources";
import { useWorkspace } from "@/stores/workspace";
import styles from "./ScriptViewer.module.css";

const token =
  /(\/\/.*|#.*|\(\*.*?\*\)|"[^"\n]*"|'[^'\n]*'|\b(?:const|import|from|function|new|return|class|public|private|type|extends|interface|if|else|this|with|process|production|invoke|par|seq|repeat|branch|payload|quantity|PROGRAM|END_PROGRAM|VAR|END_VAR|END_IF|THEN|IF|ELSIF|ELSE|CASE|END_CASE|OF|FOR|END_FOR|DO|TRUE|FALSE|INT|BOOL|REAL)\b|\b\d+(?:\.\d+)?\b)/g;
export function SyntaxLine({ text }: { text: string }) {
  return text.split(token).map((t, i) =>
    i % 2 === 0 ? (
      t
    ) : (
      <span
        key={i}
        className={
          /^(\/\/|#|\(\*)/.test(t)
            ? styles.comment
            : /^['"]/.test(t)
              ? styles.string
              : /^\d/.test(t)
                ? styles.number
                : styles.keyword
        }
      >
        {t}
      </span>
    ),
  );
}
function SourceWindow({ source }: { source: Source }) {
  const ref = useRef<HTMLElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const pinned = useDisplay((s) => s.scriptPinned);
  const lines = useMemo(() => source.text.split(/\r?\n/), [source.text]);
  const [line, go] = useState(source.line ?? 1);
  const [query, change] = useState("");
  const hits = useMemo(
    () =>
      !query
        ? []
        : lines.flatMap((l, i) =>
            l.toLowerCase().includes(query.toLowerCase()) ? [i + 1] : [],
          ),
    [query, lines],
  );
  const jump = (next: number) => go(Math.min(lines.length, Math.max(1, next)));
  const find = (forward: boolean) => {
    if (!hits.length) return;
    jump(
      forward
        ? (hits.find((i) => i > line) ?? hits[0])
        : ([...hits].reverse().find((i) => i < line) ?? hits.at(-1)!),
    );
  };
  const close = () => useDisplay.setState({ script: null });
  useEffect(() => {
    ref.current
      ?.querySelector("[aria-current=true]")
      ?.scrollIntoView({ block: "center" });
  }, [line]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (
        e.key === "Escape" &&
        !useDisplay.getState().full &&
        !e.defaultPrevented
      )
        close();
      if (e.key.toLowerCase() === "f" && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        search.current?.focus();
      }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  return (
    <section
      ref={ref}
      role="dialog"
      aria-label={"查看 " + source.name}
      className={styles.window + " workspace-overlay"}
    >
      <div
        className={styles.bar}
        onPointerDown={(e) => {
          if ((e.target as Element).closest("button") || pinned || !ref.current)
            return;
          const win = ref.current,
            parent = win.parentElement!;
          const x = e.clientX - win.offsetLeft,
            y = e.clientY - win.offsetTop;
          const move = (event: PointerEvent) => {
            win.style.left =
              Math.max(
                0,
                Math.min(
                  parent.clientWidth - win.offsetWidth,
                  event.clientX - x,
                ),
              ) + "px";
            win.style.top =
              Math.max(
                0,
                Math.min(
                  parent.clientHeight - win.offsetHeight,
                  event.clientY - y,
                ),
              ) + "px";
          };
          const el = e.currentTarget;
          el.setPointerCapture(e.pointerId);
          el.addEventListener("pointermove", move);
          el.addEventListener(
            "lostpointercapture",
            () => el.removeEventListener("pointermove", move),
            { once: true },
          );
        }}
      >
        <FileCode2 size={16} />
        <strong>{source.name}</strong>
        <button
          className="icon-button"
          title="固定窗口位置"
          aria-pressed={pinned}
          onClick={() => useDisplay.setState({ scriptPinned: !pinned })}
        >
          <Pin size={14} />
        </button>
        <button
          className="icon-button"
          title="下载源码"
          onClick={() =>
            download(source.name.split("/").pop()!, source.text, "text/plain")
          }
        >
          <Download size={14} />
        </button>
        <button className="icon-button" aria-label="关闭脚本" onClick={close}>
          <X size={16} />
        </button>
      </div>
      <div className={styles.meta}>
        <span>{source.version}</span>
        <code title={source.hash}>{source.hash.slice(0, 12)}</code>
        <span>只读</span>
      </div>
      <div className={styles.search}>
        <Search size={14} />
        <input
          ref={search}
          aria-label="查找源码"
          placeholder="查找"
          value={query}
          onChange={(e) => change(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") find(!e.shiftKey);
          }}
        />
        <small>{query ? hits.length + " 处" : ""}</small>
        <button
          title="上一处"
          disabled={!hits.length}
          onClick={() => find(false)}
        >
          <ArrowUp size={13} />
        </button>
        <button
          title="下一处"
          disabled={!hits.length}
          onClick={() => find(true)}
        >
          <ArrowDown size={13} />
        </button>
        <label>
          行{" "}
          <input
            key={line}
            type="number"
            min={1}
            max={lines.length}
            defaultValue={line}
            onKeyDown={(e) => {
              if (e.key === "Enter") jump(Number(e.currentTarget.value) || 1);
            }}
          />
        </label>
      </div>
      <pre className={styles.code} tabIndex={0}>
        {lines.map((l, i) => (
          <div
            key={i}
            data-hit={hits.includes(i + 1)}
            aria-current={i + 1 === line}
            onClick={() => go(i + 1)}
          >
            <span className={styles.gutter}>{i + 1}</span>
            <SyntaxLine text={l} />
          </div>
        ))}
      </pre>
    </section>
  );
}
export function ScriptViewer() {
  const source = useDisplay((s) => s.script);
  const owner = useWorkspace(() => currentOwner());
  return source && source.owner === owner ? (
    <SourceWindow source={source} key={source.hash + "/" + source.line} />
  ) : null;
}
