import { useEffect, useRef } from "react";
import { useWorkspace } from "@/stores/workspace";

export function SwitchDialog() {
  const choice = useWorkspace((s) => s.pendingSwitch);
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (choice) ref.current?.showModal();
    else ref.current?.close();
  }, [choice]);
  return (
    <dialog
      className="confirm-switch"
      aria-label="切换场景"
      ref={ref}
      onCancel={() => choice?.("cancel")}
    >
      <h2>保存当前场景？</h2>
      <p>切换后，未保存的布局和参数将丢失。</p>
      <div className="row">
        <button onClick={() => choice?.("cancel")}>取消</button>
        <button onClick={() => choice?.("discard")}>放弃修改</button>
        <button className="primary" onClick={() => choice?.("save")}>
          保存并切换
        </button>
      </div>
    </dialog>
  );
}
