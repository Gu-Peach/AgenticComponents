"use client";
import { useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  ArrowDown,
  Bot,
  Clock3,
  Plus,
  Trash2,
  Globe,
  ChevronDown,
  Brain,
  FileUp,
  Eye,
  Square,
  Box,
  ChevronLeft,
  MessagesSquare,
  ClipboardList,
  CornerDownRight,
  X,
} from "lucide-react";
import { useWorkspace } from "@/stores/workspace";
import { defaultOrder, projectKey, useJobs } from "@/stores/jobs";
import {
  useConversation,
  type WebMode,
  bootAssistant,
  openThread,
  removeThread,
  refreshHistory,
  newThread,
  showThinking,
  send,
  stopResponse,
} from "@/stores/conversations";
import type { Frame } from "@/contracts/assistant";
import { AgentPanel } from "./AgentPanel";
import { RunFeedback } from "./RunFeedback";
import { Turn } from "./Turn";
import css from "./Conversation.module.css";
const update = useConversation.setState;
export function ConversationPanel() {
  const s = useConversation(),
    { features: c } = s;
  const [orders, setOrders] = useState(false),
    [history, setHistory] = useState(false),
    [below, setBelow] = useState(false);
  const list = useRef<HTMLDivElement>(null),
    draft = useRef<HTMLTextAreaElement>(null),
    file = useRef<HTMLInputElement>(null),
    follow = useRef(true),
    scrollPosition = useRef(0);
  const key = useWorkspace(() => projectKey()),
    meta = useWorkspace((x) => x.sceneMeta),
    project = useWorkspace((x) => x.project),
    locked = useWorkspace((x) => x.documentLocked),
    selected = useWorkspace((x) => x.selectedSceneDeviceId || x.selectedId);
  const job = useJobs(),
    loaded = !!(project?.instances.length || project?.scenePackages?.length);
  const busy = !!s.active || !!s.claiming;
  const grouped = new Map<string, Frame[]>();
  for (const f of s.events) {
    if (!grouped.has(f.turnId)) grouped.set(f.turnId, []);
    grouped.get(f.turnId)!.push(f);
  }
  const turns = [...grouped.values()];
  const last = s.events.at(-1),
    usage = s.events.filter((x) => x.usage),
    batch = usage.at(-1)?.usage?.batch;
  useEffect(() => {
    void bootAssistant();
  }, []);
  useEffect(() => {
    const id = requestAnimationFrame(() => {
      const el = list.current;
      if (!el) return;
      if (follow.current || last?.type === "user") {
        el.scrollTop = el.scrollHeight;
        scrollPosition.current = el.scrollTop;
        follow.current = true;
        setBelow(false);
      } else if (el.scrollHeight - el.scrollTop - el.clientHeight > 42)
        setBelow(true);
    });
    return () => cancelAnimationFrame(id);
  }, [s.events, s.temp, last, history, orders]);
  function fill(text: string) {
    update({ draft: text });
    draft.current?.focus();
  }
  if (c && !c.enabled) return <AgentPanel />;
  if (orders)
    return (
      <div className={css.shell}>
        <button className={css.back} onClick={() => setOrders(false)}>
          <ChevronLeft size={14} />
          返回工作台助手
        </button>
        <div className={css.legacy}>
          <AgentPanel />
        </div>
      </div>
    );
  const actionsDisabled =
    !c?.configured || busy || locked || !loaded || !s.attach;
  const noTools = !!c && !c.tools && !c.structured;
  const webDisabled = !c?.web
    ? "未配置 Tavily 免费搜索"
    : noTools
      ? "当前模型仅支持文本，无法使用搜索工具"
      : "";
  const webLabel = {
    off: "联网",
    auto: "本轮联网",
    required: "本轮必搜",
    session: "会话联网",
  }[s.web];
  return (
    <section
      className={css.shell}
      aria-label="订单与 Agent"
      data-assistant="v2"
    >
      <header className={css.head}>
        <b>工作台助手</b>
        <button
          aria-label="历史会话"
          title="历史会话"
          aria-pressed={history}
          onClick={() => {
            setHistory(!history);
            if (!history) void refreshHistory();
          }}
        >
          <Clock3 size={14} />
        </button>
        <button
          disabled={busy}
          aria-label="新对话"
          title="新对话"
          onClick={() => {
            setHistory(false);
            newThread();
            follow.current = true;
          }}
        >
          <Plus size={15} />
        </button>
        <button
          title="原有工单、历史产物和本地工具"
          onClick={() => setOrders(true)}
        >
          <ClipboardList size={13} />
          工单
        </button>
      </header>
      {history ? (
        <div className={css.list}>
          <div className={css.speaker}>
            <MessagesSquare size={14} />
            历史会话
          </div>
          {s.history.map((h) => (
            <div className={css.hrow} key={h.id}>
              <button
                disabled={busy}
                onClick={() => {
                  setHistory(false);
                  follow.current = true;
                  void openThread(h.id);
                }}
              >
                <b>{h.name}</b>
                <small>
                  {new Date(h.updated).toLocaleString()} · {h.count} 次
                </small>
              </button>
              <button
                disabled={busy}
                aria-label="删除会话"
                onClick={() => {
                  if (confirm("删除这段会话记录？已有程序与运行记录保留。"))
                    void removeThread(h.id);
                }}
              >
                <Trash2 size={13} />
              </button>
            </div>
          ))}
          {!s.history.length && <p>暂无历史会话</p>}
          <button className={css.back} onClick={() => setHistory(false)}>
            返回对话
          </button>
        </div>
      ) : (
        <>
          <div className={css.context}>
            {c?.specialists && (
              <button
                aria-pressed={!!s.specialists}
                disabled={busy}
                title="对照实验，启用后会增加模型请求"
                onClick={() => update({ specialists: !s.specialists })}
              >
                专业协作
              </button>
            )}
            {loaded ? (
              <button
                aria-pressed={s.attach}
                onClick={() => update({ attach: !s.attach })}
                title="允许助手读取场景摘要与工具结果，不上传模型文件"
              >
                <Box size={12} />
                {s.attach
                  ? (meta?.sceneId?.slice(0, 12) || "当前现场") +
                    " · v" +
                    project?.revision
                  : "引用当前现场"}
                {s.attach && <X size={11} />}
              </button>
            ) : (
              <small>未加载场景 · 可直接对话</small>
            )}
            {s.attach && selected && loaded && (
              <button
                onClick={() => fill(s.draft + "@" + selected + " ")}
                title="插入选中设备"
              >
                @{selected.slice(0, 12)}
              </button>
            )}
          </div>
          <div
            className={css.list}
            ref={list}
            onScroll={(e) => {
              const el = e.currentTarget;
              if (el.scrollHeight - el.scrollTop - el.clientHeight < 34)
                follow.current = true;
              else if (el.scrollTop < scrollPosition.current)
                follow.current = false;
              scrollPosition.current = el.scrollTop;
              if (follow.current) setBelow(false);
            }}
          >
            {!turns.length && (
              <div className={css.welcome}>
                <Bot size={23} />
                <b>{loaded ? "要怎样处理这个现场？" : "今天想了解什么？"}</b>
                <p>
                  {loaded
                    ? "可以查设备、规划订单或解释仿真反馈。运行前会请你确认。"
                    : "先聊一个问题，或从左侧加载场景，再一起规划工艺。"}
                </p>
                {(loaded
                  ? [
                      "有哪些设备和可用行为？",
                      "解释一下工艺点与空间接口的区别",
                      "查看当前仿真进度",
                    ]
                  : ["你能做什么？", "如何搭建一个分拣场景？"]
                ).map((q) => (
                  <button key={q} onClick={() => fill(q)}>
                    <CornerDownRight size={13} />
                    {q}
                  </button>
                ))}
              </div>
            )}
            {turns.map((rows, i) => (
              <Turn
                key={rows[0].turnId}
                rows={rows}
                latest={i === turns.length - 1}
              />
            ))}
            <RunFeedback />
          </div>
          {below && (
            <button
              className={css.newer}
              onClick={() => {
                follow.current = true;
                setBelow(false);
                if (list.current)
                  list.current.scrollTop = list.current.scrollHeight;
              }}
            >
              有新进展 <ArrowDown size={12} />
            </button>
          )}
        </>
      )}
      {s.error && (
        <div className={css.fault}>
          {s.error}
          <button onClick={() => update({ error: undefined })}>
            <X size={12} />
          </button>
        </div>
      )}
      {!history && (
        <footer className={css.footer}>
          {loaded && (
            <div className={css.quick}>
              <button
                title="将场景样例填入输入框"
                disabled={busy}
                onClick={() => fill(defaultOrder())}
              >
                填入订单
              </button>
              <button
                disabled={actionsDisabled || noTools}
                onClick={() => void send("plan")}
              >
                仅规划
              </button>
              <button
                disabled={actionsDisabled || noTools}
                onClick={() => void send("run")}
              >
                规划并运行
              </button>
              <button
                aria-label="导入订单"
                title="导入订单 JSON"
                onClick={() => file.current?.click()}
              >
                <FileUp size={13} />
              </button>
              <input
                hidden
                type="file"
                accept=".json"
                ref={file}
                onChange={async (e) => {
                  const f = e.target.files?.[0];
                  if (f) {
                    try {
                      if (f.size > 20000) throw Error();
                      const text = await f.text();
                      JSON.parse(text);
                      fill(text);
                    } catch {
                      update({ error: "请选择有效的小型 JSON 订单" });
                    }
                  }
                  e.target.value = "";
                }}
              />
            </div>
          )}
          <div className={css.input}>
            <textarea
              aria-label="给工作台助手发消息"
              ref={draft}
              rows={3}
              value={s.draft}
              onChange={(e) => update({ draft: e.target.value })}
              placeholder="输入问题或订单，Enter 发送…"
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  if (!busy) void send();
                }
              }}
            />
            <div className={css.switches}>
              <div
                className={css.web}
                title={
                  webDisabled ||
                  (s.web === "off"
                    ? "允许本轮按需检索公开资料"
                    : "点击关闭联网，右侧切换模式")
                }
              >
                <button
                  aria-label="联网"
                  aria-pressed={s.web !== "off"}
                  disabled={!!webDisabled || busy}
                  onClick={() =>
                    update({ web: s.web === "off" ? "auto" : "off" })
                  }
                >
                  <Globe size={12} />
                  {webLabel}
                </button>
                <label title={webDisabled || "选择联网模式"}>
                  <ChevronDown size={13} />
                  <select
                    aria-label="联网模式"
                    value={s.web}
                    disabled={!!webDisabled || busy}
                    onChange={(e) => update({ web: e.target.value as WebMode })}
                  >
                    <option value="off">关闭联网</option>
                    <option value="auto">本轮按需检索</option>
                    <option value="required">本轮必须检索</option>
                    <option value="session">本会话按需检索</option>
                  </select>
                </label>
              </div>
              <button
                aria-pressed={s.deep}
                disabled={!c?.thinking}
                title={
                  c?.thinking ? "开启本轮深度思考" : "当前端点未验证深度能力"
                }
                onClick={() => update({ deep: !s.deep })}
              >
                <Brain size={12} />
                深度思考
              </button>
              <button
                aria-label="显示思考过程"
                aria-pressed={s.show}
                disabled={!c?.thinking}
                title="显示或清除模型公开返回的临时思考内容"
                onClick={() => showThinking(!s.show)}
              >
                <Eye size={13} />
              </button>
              {s.active ? (
                <button
                  className="primary"
                  title="停止回复"
                  aria-label="停止回复"
                  onClick={() => void stopResponse()}
                >
                  <Square size={13} />
                </button>
              ) : (
                <button
                  className="primary"
                  aria-label="发送"
                  title="发送"
                  disabled={!s.draft.trim() || !c?.configured || !!s.claiming}
                  onClick={() => void send()}
                >
                  <ArrowUp size={15} />
                </button>
              )}
            </div>
          </div>
          {s.active &&
            job.busy &&
            job.key === key &&
            job.token === s.active && (
              <button onClick={() => void stopResponse(true)}>
                取消工艺作业
              </button>
            )}
          <details className={css.usage}>
            <summary title="查看用量与数据范围">
              {c?.model ?? "正在连接"} · 本会话 {usage.length} 次
              {batch !== undefined ? " · 批次 " + batch : ""}
            </summary>
            <div>
              发送消息与授权的设备或工步摘要。每轮最多{" "}
              {c?.limits.modelCallsPerTurn} 次请求，模型可能计费。
              {noTools ? "当前仅支持文本。" : ""}
            </div>
            <div>
              {webDisabled ||
                "每轮最多检索一次，仅用免费积分。会话联网在切换会话或刷新时关闭。"}
              累计已知 {usage.reduce((n, x) => n + (x.usage?.tokens || 0), 0)}{" "}
              tokens。
            </div>
          </details>
        </footer>
      )}
    </section>
  );
}
