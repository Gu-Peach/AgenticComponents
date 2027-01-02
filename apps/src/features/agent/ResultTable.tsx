import { useState } from "react";
import { ArrowUpRight, ListFilter } from "lucide-react";
import {
  artifactURL,
  focusActor,
  showGenerated,
  useActiveResult,
  useJobs,
} from "@/stores/jobs";
import { useDisplay } from "@/stores/display";
import type { ResultBlock, ResultRow } from "@/contracts/assistant";
import { reportError } from "@/commands/workspaceCommands";
import css from "./Conversation.module.css";

export function ResultTable({
  block: b,
  current,
}: {
  block: ResultBlock;
  current: boolean;
}) {
  const [q, setQ] = useState(""),
    [more, setMore] = useState(false),
    [focus, setFocus] = useState<string>(),
    [sort, setSort] = useState<number>();
  const active = useActiveResult(),
    selected = useJobs((s) => s.pointId || s.stepId);
  const valid =
    current &&
    (!b.jobId || active?.jobId === b.jobId || active?.parentJobId === b.jobId);
  const filtered = b.rows.filter((row) =>
    row.cells.join(" ").toLowerCase().includes(q.trim().toLowerCase()),
  );
  if (sort !== undefined)
    filtered.sort((a, c) =>
      String(a.cells[sort]).localeCompare(c.cells[sort], "zh", {
        numeric: true,
      }),
    );
  const visible = more || q ? filtered : filtered.slice(0, 6);
  const select = (row: ResultRow) => {
    setFocus(focus === row.id ? undefined : row.id);
    if (!valid) return;
    if (row.actor) focusActor(row.actor);
    if (row.step || row.point) {
      useJobs.setState({ stepId: row.step, pointId: row.point });
      useDisplay.setState({ view: "scene", script: null });
    }
    if (b.kind === "program" && active?.program)
      void showGenerated(active)?.catch(reportError);
  };
  return (
    <div className={css.table} data-block={b.kind}>
      <div className={css.caption}>
        <b>{b.title}</b>
        {!valid && b.kind !== "sources" && <small>历史版本</small>}
      </div>
      {b.rows.length > 6 && (
        <label className={css.filter}>
          <ListFilter size={13} />
          <input
            value={q}
            aria-label="筛选表格"
            placeholder="筛选结果"
            onChange={(e) => setQ(e.target.value)}
          />
        </label>
      )}
      {b.kind === "sources" ? (
        visible.map((row) => (
          <div key={row.id} className={css.source}>
            <a target="_blank" rel="noreferrer" href={row.url}>
              [{row.id}] {row.cells[0]} <ArrowUpRight size={12} />
            </a>
            <small>{row.cells[1]}</small>
            <details>
              <summary>查看摘录与时间</summary>
              {row.detail}
            </details>
          </div>
        ))
      ) : (
        <>
          <div className={css.columns}>
            {b.columns.slice(0, 3).map((col, i) => (
              <button
                key={col}
                title="切换排序"
                onClick={() => setSort(sort === i ? undefined : i)}
              >
                {col}
                {sort === i ? " ↑" : ""}
              </button>
            ))}
          </div>
          {visible.map((row) => (
            <div key={row.id}>
              <button
                className={css.line}
                title={[...row.cells, row.detail].filter(Boolean).join(" · ")}
                aria-expanded={focus === row.id}
                aria-pressed={!!(valid && selected && selected === row.id)}
                onClick={() => select(row)}
              >
                {row.cells.slice(0, 3).map((v, i) => (
                  <span key={i}>{v}</span>
                ))}
              </button>
              {focus === row.id && (
                <div className={css.rowInfo}>
                  {b.columns.map((c, i) => (
                    <span key={c}>
                      {c}　{row.cells[i]}
                    </span>
                  ))}
                  <span>{row.detail}</span>
                </div>
              )}
            </div>
          ))}
        </>
      )}
      {!visible.length && <p>没有匹配项</p>}
      {filtered.length > 6 && !q && (
        <button className={css.more} onClick={() => setMore(!more)}>
          {more ? "收起" : "展开全部 " + filtered.length + " 项"}
        </button>
      )}
      {b.jobId && (
        <div className={css.evidence}>
          {(b.kind === "program"
            ? ["program", "tree", "st", "goal"]
            : ["top", "oblique", "steps", "points"]
          ).map((id, i) => (
            <a
              key={id}
              target="_blank"
              rel="noreferrer"
              href={artifactURL(b.jobId!, id)}
            >
              {
                (b.kind === "program"
                  ? ["源码", "控制树", "PLC ST", "任务书"]
                  : ["俯视", "斜视", "工步", "点表"])[i]
              }
            </a>
          ))}
        </div>
      )}
    </div>
  );
}
