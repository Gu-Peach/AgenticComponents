// 本地图册不依赖服务器。三维点与相机投影随页面内嵌，所有图片和核验链接均用相对路径。
"use strict";
const byId = (id) => document.getElementById(id);
const data = JSON.parse(byId("metadata").textContent);
byId("jump").addEventListener("change", (e) => {
  if (e.target.value) location.href = e.target.value;
});

function filters(group) {
  const el = byId(group);
  if (!el) return;
  function refresh() {
    const controls = [...el.querySelectorAll("select,input")];
    let count = 0;
    for (const target of document.querySelectorAll("." + group)) {
      target.hidden = !controls.every(
        (c) =>
          !c.value ||
          (c.tagName === "INPUT"
            ? target.textContent
                .toLowerCase()
                .includes(c.value.trim().toLowerCase())
            : target.dataset[c.dataset.filter] === c.value),
      );
      if (!target.hidden) count++;
    }
    el.querySelector("output").textContent = "显示 " + count + " 项";
  }
  el.addEventListener("input", refresh);
  el.addEventListener("change", refresh);
  el.querySelector("button").onclick = () => {
    for (const e of el.querySelectorAll("input,select")) e.value = "";
    refresh();
  };
  refresh();
}
filters("cases");
filters("matrix");
filters("experiments");

if (data.points) {
  const { points, colors, groups } = data;
  const svg = byId("canvas"),
    layer = byId("points"),
    layout = byId("layout"),
    outline = byId("outline");
  let view = "top",
    chosen = -1,
    items = [],
    scale = 1,
    dx = 0,
    dy = 0;
  let dragging = null,
    moved = false;
  function switchStatic(which) {
    for (const e of document.querySelectorAll("[data-view]"))
      e.classList.toggle("on", e.dataset.view === which);
    view = which;
    const file =
      "../" +
      (view === "top" ? "figures" : "oblique") +
      "/" +
      data.scene +
      ".png";
    byId("main-image").src = file;
    byId("main-link").href = file;
    layout.setAttribute("href", "views/" + view + "-layout.png");
    reset();
    plot();
    if (chosen >= 0) select(chosen, false);
  }
  for (const e of document.querySelectorAll("[data-view]"))
    e.onclick = () => switchStatic(e.dataset.view);
  const circle = (x, y, r, cls) => {
    const dot = document.createElementNS(
      "http://www.w3.org/2000/svg",
      "circle",
    );
    for (const [attr, val] of Object.entries({
      cx: x,
      cy: y,
      r: r,
      class: cls,
    }))
      dot.setAttribute(attr, val);
    return dot;
  };
  function viewport() {
    const w = 1120 / scale,
      h = 730 / scale;
    dx = Math.max(0, Math.min(dx, 1120 - w));
    dy = Math.max(0, Math.min(dy, 730 - h));
    svg.setAttribute("viewBox", [dx, dy, w, h].join(" "));
    byId("ratio").textContent = Math.round(scale * 100) + "%";
    for (const dot of layer.children)
      dot.setAttribute("r", 5 / Math.sqrt(scale));
    for (const dot of outline.children)
      dot.setAttribute("r", 11 / Math.sqrt(scale));
  }
  function zoom(next, x = 560, y = 365) {
    const before = scale;
    scale = Math.min(12, Math.max(1, next));
    dx += x / before - x / scale;
    dy += y / before - y / scale;
    viewport();
  }
  function reset() {
    scale = 1;
    dx = 0;
    dy = 0;
    viewport();
  }
  function coords(e) {
    const r = svg.getBoundingClientRect();
    return [
      ((e.clientX - r.left) / r.width) * 1120,
      ((e.clientY - r.top) / r.height) * 730,
    ];
  }
  byId("plus").onclick = () => zoom(scale * 1.45);
  byId("minus").onclick = () => zoom(scale / 1.45);
  byId("reset").onclick = reset;
  svg.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      zoom(scale * (e.deltaY < 0 ? 1.25 : 0.8), ...coords(e));
    },
    { passive: false },
  );
  svg.addEventListener("pointerdown", (e) => {
    dragging = [...coords(e), dx, dy];
    moved = false;
    svg.setPointerCapture(e.pointerId);
  });
  svg.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    const [x, y] = coords(e);
    if (Math.hypot(dragging[0] - x, dragging[1] - y) > 3) moved = true;
    if (moved) {
      dx = dragging[2] + (dragging[0] - x) / scale;
      dy = dragging[3] + (dragging[1] - y) / scale;
      viewport();
    }
  });
  svg.addEventListener("pointercancel", () => {
    dragging = null;
  });
  svg.addEventListener("pointerup", (e) => {
    if (!dragging) return;
    dragging = null;
    if (moved) return;
    let [x, y] = coords(e);
    x = dx + x / scale;
    y = dy + y / scale;
    const closest = items.filter(
      (i) =>
        Math.hypot(x - points[i][view][0], y - points[i][view][1]) * scale <=
        14,
    );
    if (!closest.length) return;
    closest.sort(
      (a, b) =>
        Math.hypot(x - points[a][view][0], y - points[a][view][1]) -
        Math.hypot(x - points[b][view][0], y - points[b][view][1]),
    );
    const pick = closest[(closest.indexOf(chosen) + 1) % closest.length];
    select(pick, true);
  });
  function select(index, scroll) {
    chosen = index;
    const p = points[index],
      xy = p[view];
    const pin=byId("pin");
    pin.value=Array.from(pin.options).some(o=>o.value===p.id)?p.id:"";
    outline.replaceChildren(circle(...xy, 11 / Math.sqrt(scale), "chosen"));
    byId("point-title").textContent = [
      p.step,
      p.transition,
      p.actor,
      p.role,
      p.slot || p.ref || "",
    ].join("  ");
    byId("point-xyz").textContent =
      "X / Y / Z   (" + p.pos.map((x) => x.toFixed(5)).join(", ") + ") m";
    byId("point-extra").textContent = p.info;
    for (const tr of byId("point-body").children)
      tr.classList.toggle("selected", Number(tr.dataset.i) === index);
    const row = byId("pt-" + index);
    if (scroll && row) {
      const list = byId("point-scroll");
      list.scrollTop +=
        row.getBoundingClientRect().top -
        list.getBoundingClientRect().top -
        list.clientHeight / 2;
    }
    if (
      xy[0] < dx ||
      xy[1] < dy ||
      xy[0] > dx + 1120 / scale ||
      xy[1] > dy + 730 / scale
    ) {
      dx = xy[0] - 560 / scale;
      dy = xy[1] - 365 / scale;
      viewport();
    }
  }
  function plot() {
    layer.replaceChildren();
    outline.replaceChildren();
    const tbody = byId("point-body");
    tbody.replaceChildren();
    const kind = byId("category").value,
      agent = byId("actor").value;
    const search = byId("keyword").value.trim().toLowerCase();
    items = [];
    points.forEach((point, i) => {
      if (
        kind === "main"
          ? point.group === "other"
          : kind !== "" && kind !== point.group
      )
        return;
      if (agent && point.actor !== agent) return;
      if (
        search &&
        ![
          point.role,
          point.ref,
          point.slot,
          point.info,
          point.subject,
          point.actor,
          point.step,
          point.transition,
        ]
          .join(" ")
          .toLowerCase()
          .includes(search)
      )
        return;
      items.push(i);
      const spot = circle(...point[view], 5 / Math.sqrt(scale), "hit");
      spot.setAttribute("fill", colors[point.group]);
      const tag = document.createElementNS(
        "http://www.w3.org/2000/svg",
        "title",
      );
      tag.textContent =
        point.actor +
        "  " +
        point.role +
        "  " +
        (point.slot || point.ref || point.subject);
      spot.append(tag);
      layer.append(spot);
      const row = document.createElement("tr");
      row.tabIndex = 0;
      row.id = "pt-" + i;
      row.dataset.i = i;
      row.className = "pointrow";
      for (const label of [
        point.transition,
        point.actor,
        point.role,
        point.slot || point.ref || point.subject,
        point.pos[1].toFixed(3),
      ]) {
        const td = document.createElement("td");
        td.textContent = label;
        row.append(td);
      }
      row.children[2].style.color = colors[point.group];
      row.onclick = () => select(i, false);
      row.onkeydown = (e) => {
        if (e.key === "Enter") select(i, false);
      };
      tbody.append(row);
    });
    byId("showing").textContent = items.length + " / " + points.length;
    selectOrClear();
  }
  function selectOrClear() {
    if (items.length) {
      select(items.includes(chosen) ? chosen : items[0], false);
      return;
    }
    chosen = -1;
    byId("point-title").textContent = "没有符合条件的工艺点";
    byId("point-xyz").textContent = "";
    byId("point-extra").textContent = "";
  }
  for (const ctl of ["category", "actor", "keyword"])
    byId(ctl).addEventListener("input", plot);
  byId("pin").onchange=()=>{
    const id=byId("pin").value;
    if(!id)return;
    const i=points.findIndex(item=>item.id===id);
    if(i<0)return;
    chosen=i;
    byId("category").value="main";
    byId("actor").value="";
    byId("keyword").value="";
    plot();
    const xy=points[i][view];
    scale=2.4;dx=xy[0]-560/scale;dy=xy[1]-365/scale;
    viewport();
    select(i,true);
  };
  byId("unfilter").onclick = () => {
    byId("category").value = "";
    byId("actor").value = "";
    byId("keyword").value = "";
    plot();
  };
  switchStatic("top");
}
