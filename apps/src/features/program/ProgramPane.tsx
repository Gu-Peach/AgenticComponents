import {
  useMemo,
  useRef,
  useState,
  useEffect,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import {
  ChevronDown,
  ChevronRight,
  FileCode2,
  LocateFixed,
  Maximize2,
  Minus,
  Plus,
  Search,
} from "lucide-react";
import { useActiveScene } from "@/hooks/useActiveScene";
import {
  useActiveResult,
  useJobs,
  showGenerated,
  focusActor,
} from "@/stores/jobs";
import { useDisplay } from "@/stores/display";
import { sceneRuntimeController as controller } from "@/services/SceneRuntimeController";
import { runtimeController } from "@/services/RuntimeController";
import { artifact } from "@/services/jobArtifacts";
import { sha256 } from "@/domain/validateGlb";
import { showProcess, showSource } from "@/services/programSources";
import { SyntaxLine } from "@/features/workspace/ScriptViewer";
import {
  childrenOf,
  decodeProcessNode,
  type ProcessNode,
} from "@/contracts/process-ir";
import type { ScenePackageInstance } from "@/contracts/scene-package";
import type { JobResult } from "@/contracts/jobs";
import styles from "./ProgramPane.module.css";

interface State {
  state: number;
  source: string;
  parent: number;
  command: number;
  resources: string[];
  children: number[];
  lane: number;
  ordinal: number;
  iteration: number[];
  stLines: [number, number];
  scanLine?: number;
}
interface Command {
  device: string;
  behavior: string;
  subjectId?: string;
  arguments: Record<string, unknown> & { angleTag?: { value: number } };
  payload?: { fields: Record<string, unknown> };
}
interface Projection {
  st: string;
  origin: string;
  programHash: string;
  stHash: string;
  states: State[];
  commands: (Command | null)[];
  structure: {
    title: string;
    start: number;
    end: number;
    depth: number;
    kind: string;
  }[];
  bindings: Record<string, unknown>;
  ports: Record<string, unknown>;
}
const names = {
  seq: "→ 顺序",
  par: "⇉ 并行",
  repeat: "↻ 循环",
  invoke: "调用",
  branch: "◇ 分支",
  delay: "延时",
  fail: "终止",
  "with-control": "连续",
};
function nodes(root: ProcessNode): ProcessNode[] {
  return [root, ...childrenOf(root).flatMap(nodes)];
}
function title(n: ProcessNode) {
  return n.kind === "invoke"
    ? (n.device.kind === "ref" ? n.device.name : "") + "." + n.behavior
    : names[n.kind];
}
export function ProgramTabs() {
  const view = useDisplay((s) => s.view);
  const active = useActiveScene();
  const generated = useActiveResult()?.program;
  if (!active?.bundle.source_hashes["process.py"] && !generated) return null;
  return (
    <div role="tablist" aria-label="中央视图" className={styles.tabs}>
      {(
        [
          ["scene", "三维"],
          ["process", "行为控制树"],
          ["st", "PLC ST 树"],
        ] as const
      ).map(([id, label]) => (
        <button
          key={id}
          role="tab"
          aria-selected={id === view}
          onClick={() =>
            useDisplay.setState({
              view: id,
              script: null,
              focusNode: undefined,
            })
          }
        >
          {label}
        </button>
      ))}
    </div>
  );
}

async function load(
  source: string,
  scene?: ScenePackageInstance,
  result?: JobResult,
) {
  let projection: Projection;
  if (result) projection = await artifact(result.jobId, "view");
  else {
    const response = await fetch(
      "/api/programs/" + scene!.bundle.id + "?hash=" + scene!.bundleHash,
    );
    const body = await response.json();
    if (!response.ok) throw Error(body.error ?? "无法读取 ST");
    projection = body;
  }
  if (
    projection.programHash !== source ||
    (await sha256(new TextEncoder().encode(projection.st).buffer)) !==
      projection.stHash
  )
    throw Error("PLC ST 与工艺源码版本不同");
  return projection;
}

export function ProgramPane() {
  const scene = useActiveScene();
  const result = useActiveResult();
  const view = useDisplay((s) => s.view);
  const selected = useDisplay((s) => s.version);
  const active = useSyncExternalStore(
    controller.subscribe,
    () =>
      scene &&
      controller.configuration(scene.id)?.bundle.source_hashes["process.py"],
    () => undefined,
  );
  const useNew =
    !!result?.program &&
    (!scene?.bundle.source_hashes["process.py"] ||
      (active ? active === result.program.hash : selected === "generated"));
  const hash = useNew
    ? result!.program!.hash
    : scene?.bundle.source_hashes["process.py"];
  if (view === "scene" || !hash) return null;
  return (
    <Trees
      key={hash}
      scene={scene}
      source={hash}
      available={
        !!scene?.bundle.source_hashes["process.py"] &&
        !!result?.program &&
        !active
      }
      result={useNew ? result : undefined}
    />
  );
}
type Props = {
  scene?: ScenePackageInstance;
  result?: JobResult;
  source: string;
  available: boolean;
};
function Trees({ scene, result, source, available }: Props) {
  const view = useDisplay((s) => s.view);
  const [projection, show] = useState<Projection>();
  const [error, fail] = useState("");
  const [stateId, pick] = useState(1);
  const focusNode = useDisplay((s) => s.focusNode);
  const [highlight, select] = useState<string>();
  const [zoom, scale] = useState(1);
  const [folded, fold] = useState<Set<string>>(new Set());
  const [query, search] = useState("");
  const [syntax, outline] = useState(false);
  const [range, mark] = useState<[number, number]>();
  const stage = useRef<HTMLDivElement>(null);
  const diagram = useRef<HTMLDivElement>(null);
  const code = useRef<HTMLPreElement>(null);
  const current = useSyncExternalStore(
    controller.subscribe,
    () => scene && controller.snapshot(scene.id),
    () => undefined,
  );
  const local = useSyncExternalStore(
    runtimeController.subscribe,
    runtimeController.snapshot,
    runtimeController.snapshot,
  );
  const root = useMemo(
    () =>
      decodeProcessNode(result?.program?.body ?? scene!.bundle.process.body),
    [scene, result],
  );
  const all = useMemo(() => nodes(root), [root]);
  const states = projection?.states;
  const selected = focusNode
    ? states?.find((row) => row.source === focusNode)
    : states?.[stateId - 1];
  const selectedId = focusNode ?? highlight ?? selected?.source ?? root.id;
  const node = all.find((n) => n.id === selectedId) ?? root;
  const command = projection?.commands[selected?.command ?? 0];
  const lines = useMemo(
    () => projection?.st.split(/\r?\n/) ?? [],
    [projection],
  );
  const focusRange = range ?? selected?.stLines;
  const firstLine = focusRange?.[0] ?? 1;
  const runtime = current?.process.activations ?? [];
  const running = new Set(
    runtime
      .filter(
        (a) =>
          a.requestId &&
          !["succeeded", "cancelled", "failed"].includes(a.state),
      )
      .map((a) => a.node),
  );
  if (!scene && local.workcell?.step && local.status === "running")
    running.add(local.workcell.step);

  useEffect(() => {
    let live = true;
    void load(source, scene, result)
      .then((data) => {
        if (live) show(data);
      })
      .catch((e) => {
        if (live) fail(e.message);
      });
    return () => {
      live = false;
    };
  }, [scene, result, source]);

  useEffect(() => {
    const scroller = stage.current;
    if (!scroller) return;
    scroller
      .querySelector('[data-current="true"]')
      ?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [stateId, view, syntax, selectedId]);
  useEffect(() => {
    code.current?.querySelector("mark")?.scrollIntoView({ block: "nearest" });
  }, [firstLine, view]);
  function choose(id: string, state?: number) {
    useDisplay.setState({ focusNode: undefined });
    select(id);
    pick(state ?? states?.find((s) => s.source === id)?.state ?? 1);
    mark(undefined);
    outline(false);
    useJobs.setState({ stepId: result?.program?.lineMap[id] });
  }
  function currentAction() {
    const active =
      runtime.filter((a) => running.has(a.node)).at(-1) ??
      runtime.filter((a) => a.requestId).at(-1);
    const id = active?.node ?? local.workcell?.step;
    if (!id) return;
    const count = runtime.filter((a) => a.node === id).length;
    fold(new Set());
    choose(
      id,
      states?.filter((s) => s.source === id)[Math.max(0, count - 1)]?.state,
    );
  }
  function sourceLine(n: ProcessNode) {
    if (result) void showGenerated(result, n.source?.line);
    else if (scene) void showProcess(scene, n.source?.line);
  }
  function openST() {
    if (projection)
      void showSource(async () => ({
        text: projection.st,
        name: "ACMain / program.st",
        language: "st",
        version: projection.origin,
        hash: projection.stHash,
        line: firstLine,
      }));
  }
  function render(n: ProcessNode): ReactNode {
    const branches = childrenOf(n);
    const collapsed = folded.has(n.id);
    const samples = states?.filter((row) => row.source === n.id);
    const active = runtime.filter((a) => a.node === n.id).at(-1);
    const status = running.has(n.id) ? "running" : (active?.state ?? "idle");
    return (
      <div className={styles.group} key={n.id}>
        <div
          className={styles.node}
          data-kind={n.kind}
          data-current={selectedId === n.id}
          data-status={status}
          data-match={
            !!query &&
            (n.id + title(n)).toLowerCase().includes(query.toLowerCase())
          }
        >
          {branches.length > 0 && (
            <button
              aria-label={collapsed ? "展开 " + n.id : "折叠 " + n.id}
              onClick={() =>
                fold((old) => {
                  const next = new Set(old);
                  if (next.has(n.id)) next.delete(n.id);
                  else next.add(n.id);
                  return next;
                })
              }
            >
              {collapsed ? (
                <ChevronRight size={14} />
              ) : (
                <ChevronDown size={14} />
              )}
            </button>
          )}
          <button
            data-dsl-id={n.id}
            onClick={() => choose(n.id)}
            onDoubleClick={() => sourceLine(n)}
          >
            <b>
              {title(n)}{" "}
              {n.kind === "repeat" && samples?.[0]
                ? "× " + samples[0].children.length
                : ""}
            </b>
            <small>
              {n.id} {active ? "· " + status : ""}
            </small>
          </button>
        </div>
        {!collapsed && !!branches.length && (
          <div className={n.kind === "par" ? styles.parallel : styles.seq}>
            {branches.map(render)}
          </div>
        )}
        {!collapsed && n.kind === "par" && (
          <div className={styles.join}>全部完成 · 汇合</div>
        )}
      </div>
    );
  }
  const filtered = (v: string) =>
    v.toLowerCase().includes(query.toLowerCase().trim());
  const origin = projection?.origin ?? (error || "正在展开工艺…");
  return (
    <section
      aria-label="程序结构"
      className={styles.panel + " workspace-overlay"}
    >
      <div className={styles.tools}>
        {available && (
          <select
            aria-label="程序版本"
            value={result ? "generated" : "existing"}
            onChange={(e) =>
              useDisplay.setState({
                version: e.target.value as "existing" | "generated",
              })
            }
          >
            <option value="existing">已有工艺</option>
            <option value="generated">生成工艺</option>
          </select>
        )}
        <div>
          <Search size={13} />
          <input
            placeholder="搜索节点或语句"
            aria-label="搜索节点或语句"
            value={query}
            onChange={(e) => search(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                const hit = all.find((n) => filtered(n.id + title(n)));
                if (hit) {
                  fold(new Set());
                  choose(hit.id);
                }
              }
            }}
          />
        </div>
        {view === "process" ? (
          <>
            <button
              title="缩小"
              onClick={() => scale(Math.max(0.35, zoom - 0.1))}
            >
              <Minus size={13} />
            </button>
            <button title="放大" onClick={() => scale(Math.min(2, zoom + 0.1))}>
              <Plus size={13} />
            </button>
            <button
              title="适配宽度"
              onClick={() =>
                scale(
                  Math.min(
                    1,
                    Math.max(
                      0.25,
                      (stage.current!.clientWidth - 36) /
                        diagram.current!.scrollWidth,
                    ),
                  ),
                )
              }
            >
              <Maximize2 size={13} />
            </button>
          </>
        ) : (
          <button onClick={() => outline(!syntax)}>
            {syntax ? "查看状态表" : "语句结构"}
          </button>
        )}
        <button title="定位当前动作" onClick={currentAction}>
          <LocateFixed size={13} />
          当前动作
        </button>
      </div>
      <div className={styles.split}>
        <div ref={stage} className={styles.canvas}>
          {view === "process" ? (
            <div style={{ zoom }} className={styles.diagram} ref={diagram}>
              {render(root)}
            </div>
          ) : syntax ? (
            projection?.structure
              .filter((l) => filtered(l.title))
              .map((l) => (
                <button
                  key={l.start}
                  title={l.title}
                  className={styles.syntax}
                  style={{ paddingLeft: 6 + Math.min(12, l.depth) * 9 }}
                  data-current={l.start === firstLine}
                  onClick={() => mark([l.start, l.end])}
                >
                  <small>{l.start}</small>
                  {l.title}
                </button>
              ))
          ) : (
            states
              ?.filter((s) => filtered(s.source + " " + s.state))
              .map((s) => (
                <button
                  className={styles.syntax}
                  data-state={s.state}
                  data-current={stateId === s.state}
                  key={s.state}
                  onClick={() => choose(s.source, s.state)}
                >
                  <small>{s.state}</small>
                  <span
                    style={{ marginLeft: Math.min(4, s.iteration.length) * 9 }}
                  >
                    {s.source}
                  </span>
                  <small>{s.iteration.join(".")}</small>
                </button>
              ))
          )}
          {view === "process" && all.length > 20 && (
            <div className={styles.map} aria-label="控制树小地图">
              {all.map((n) => (
                <button
                  title={n.id}
                  key={n.id}
                  data-current={selectedId === n.id}
                  onClick={() => {
                    fold(new Set());
                    choose(n.id);
                  }}
                />
              ))}
            </div>
          )}
        </div>
        <div className={styles.detail}>
          <small>
            {origin} · {source.slice(0, 9)}
          </small>
          <strong>
            {all.length} 个节点 · {states?.length ?? "—"} 个状态
          </strong>
          {error && <p className="error-text">{error}</p>}
          <button onClick={() => sourceLine(node)}>
            <FileCode2 size={13} />
            process.py · 第 {node.source?.line ?? "—"} 行
          </button>
          <code>{node.id}</code>
          {result?.program?.routeMap?.[node.id]?.map((id) => {
            const step = result.steps?.find((s) => s.id === id);
            return (
              <button
                key={id}
                title="在三维现场查看此工步"
                onClick={() => {
                  useJobs.setState({
                    stepId: id,
                    pointId: undefined,
                    xray: true,
                  });
                  useDisplay.setState({ view: "scene" });
                }}
              >
                {id} · {step?.name}
              </button>
            );
          })}
          {states && (
            <div className={styles.ids}>
              {states
                .filter((s) => s.source === node.id)
                .map((s) => (
                  <button
                    key={s.state}
                    data-current={s.state === selected?.state}
                    onClick={() => choose(s.source, s.state)}
                  >
                    {s.state}
                  </button>
                ))}
            </div>
          )}
          {selected && (
            <small>
              状态 {selected.state} · 通道 {selected.lane} · 迭代{" "}
              {selected.iteration.join(" / ") || "—"}
              {current ? " · 仿真映射" : ""}
            </small>
          )}
          {command && (
            <>
              <button
                className="text-button"
                onClick={() => focusActor(command.device)}
              >
                {command.device}.{command.behavior}
              </button>
              {command.arguments.angleTag && (
                <code>
                  angleDeg[{selected?.state}] ={" "}
                  {command.arguments.angleTag.value}°
                </code>
              )}
              {command.subjectId && <code>物料 {command.subjectId}</code>}
            </>
          )}
          {projection && (
            <>
              <button onClick={openST}>
                <FileCode2 size={13} />
                program.st · 第 {firstLine} 行
              </button>
              <pre ref={code} className={styles.snippet}>
                {lines
                  .slice(Math.max(0, firstLine - 4), firstLine + 13)
                  .map((line, i) => {
                    const n = i + Math.max(1, firstLine - 3);
                    const value = (
                      <>
                        <small>{n} </small>
                        <SyntaxLine text={line} />
                        {"\n"}
                      </>
                    );
                    return focusRange &&
                      n >= firstLine &&
                      n <= focusRange[1] ? (
                      <mark key={n}>{value}</mark>
                    ) : (
                      <span key={n}>{value}</span>
                    );
                  })}
              </pre>
              {selected?.scanLine && (
                <button
                  onClick={() => mark([selected.scanLine!, selected.scanLine!])}
                >
                  查看共享扫描语句
                </button>
              )}
            </>
          )}
          {command && projection && (
            <details>
              <summary>命令、信号与条件</summary>
              <pre>
                {JSON.stringify(
                  {
                    command,
                    resources: selected?.resources,
                    ports: projection.ports[command.device],
                    binding:
                      projection.bindings[
                        command.device + "." + command.behavior
                      ],
                  },
                  null,
                  2,
                )}
              </pre>
            </details>
          )}
        </div>
      </div>
    </section>
  );
}
