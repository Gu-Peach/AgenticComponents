/** 验收专用。对工作台发布包的内存副本注入冻结变量，不改原场景、资产文件和独立任务书。 */
type Row = Record<string, any>;
function assert(that: unknown, message: string): asserts that {
  if (!that) throw Error(message);
}
function visit(node: any, fn: (item: Row) => void) {
  if (!node || typeof node !== "object") return;
  fn(node);
  for (const v of Object.values(node)) visit(v, fn);
}

/** 从动作结构匹配出入库两组轴。参数型槽位和常量型月台均由投影结果覆盖。 */
function applyAxes(b: Row, q: Row, audit: Row[]) {
  if (!q.axis.length) return;
  const jobs = b.process.task.jobs;
  const used = new Set<string>();
  visit(b.process.body, (cmd) => {
    if (
      cmd.kind !== "invoke" ||
      !["move_to_position", "lift_to_level"].includes(cmd.behavior)
    )
      return;
    const name = cmd.device.name;
    const args = cmd.arguments.position_m ?? cmd.arguments.move_to_level;
    const expr = args?.args?.[0];
    assert(expr, "直线轴缺少米制指令");
    const choices = q.axis.filter((v: Row) => v.key === name);
    const slot = expr.kind === "field";
    const selected = choices.filter(
      (v: Row) => jobs.some((j: Row) => j.slot === v.reference) === slot,
    );
    assert(selected.length, "找不到轴坐标 " + name);
    if (slot) {
      for (const job of jobs) {
        const p = selected.find((v: Row) => v.reference === job.slot);
        assert(p, "未绑定仓位 " + job.slot);
        job[expr.field] = p.value;
        audit.push({
          kind: "axis",
          device: name,
          reference: job.slot,
          value: p.value,
        });
      }
    } else {
      assert(
        expr.kind === "literal" &&
          selected.every((v: Row) => v.value === selected[0].value),
        "固定轴工位存在多值",
      );
      expr.value = selected[0].value;
      audit.push({
        kind: "axis",
        device: name,
        reference: selected[0].reference,
        value: expr.value,
      });
    }
    used.add(name + String(slot));
  });
  assert(
    used.size === new Set(q.axis.map((a: Row) => a.key)).size * 2,
    "轴参数未完全注入",
  );
}

function applyBins(b: Row, q: Row, audit: Row[]) {
  if (!Object.keys(q.bins).length) return;
  const layout = b.environment.find((x: Row) => x.bins);
  const old: Row[] = structuredClone(layout.bins);
  const replace = new Map();
  assert(new Set(Object.values(q.bins)).size === old.length, "分箱映射不完整");
  for (const bin of layout.bins) {
    const id = q.bins[bin.category];
    const current = old.find((x) => x.id === id);
    assert(current, "阶段一料箱未被发布 " + id);
    replace.set(bin.id, id);
    // 不改变物料分类、每组数量和最终目的地。重绑对应料箱的装料和取货接口。
    Object.assign(bin, { id, point: current.point, pickup: current.pickup });
    audit.push({
      kind: "bin",
      category: bin.category,
      id,
      point: bin.point,
      pickup: bin.pickup,
      group: bin.group,
    });
  }
  visit(b.process.body, (item) => {
    if (item.kind === "ref" && replace.has(item.name))
      item.name = replace.get(item.name);
  });
}

/** 按实物库存重排同构组的执行顺序，不修改组内成员、独立目标、几何和任务书。 */
function bindStock(b: Row, q: Row, audit: Row[]) {
  if (!q.stock?.some((r: Row) => r.ids.length)) return;
  const layout = b.environment?.find((v: Row) =>
    v.groups?.every?.((g: Row) => g.parts),
  );
  if (!layout) return;
  const groups: Row[] = layout.groups;
  const ordered = q.stock.map((r: Row) =>
    groups.find(
      (g) =>
        g.parts.length === r.ids.length &&
        g.parts.every((id: string) => r.ids.includes(id)),
    ),
  );
  assert(
    groups.length === ordered.length &&
      ordered.every(Boolean) &&
      new Set(ordered).size === groups.length,
    "库存与装配组不一致",
  );
  const rename = new Map<string, string>();
  groups.forEach((g, i) =>
    g.parts.forEach((id: string, j: number) =>
      rename.set(id, ordered[i].parts[j]),
    ),
  );
  // 重复体中的物料来自当前节拍参数。给它们独立的绑定字段，保留任务书中的原始物料顺序。
  const fields = new Set<string>();
  const bindings = new Set<string>();
  for (const job of b.process.task.jobs) {
    for (const [key, value] of Object.entries(job)) {
      if (typeof value !== "string") continue;
      const parts = value.split(".");
      const last = parts.at(-1)!;
      if (rename.has(last)) {
        parts[parts.length - 1] = rename.get(last)!;
        job["execution_" + key] = parts.join(".");
        fields.add(key);
      }
    }
  }
  visit(b.process.body, (item) => {
    if (item.kind === "repeat" && item.bind) bindings.add(item.bind);
  });
  visit(b.process.body, (item) => {
    if (item.kind === "ref" && rename.has(item.name))
      item.name = rename.get(item.name);
    if (item.kind === "field" && rename.has(item.field))
      item.field = rename.get(item.field);
    if (
      item.kind === "field" &&
      bindings.has(item.base?.name) &&
      fields.has(item.field)
    )
      item.field = "execution_" + item.field;
  });
  layout.groups = ordered;
  audit.push({
    kind: "stock_order",
    members: ordered.map((g: Row) => g.parts),
  });
}

/** 将已选的载具、取件缓存、上料侧、机械臂和工位按批次绑定。拒绝同一盘跨侧取料。 */
function bindGroupedLoads(b: Row, q: Row, audit: Row[]) {
  const jobs = q.operations.filter(
    (x: Row) => x.op === "load_slot" && x.grip_size,
  );
  if (!jobs.length) return;
  const layout = b.environment.find((e: Row) =>
    e.sides?.every?.((s: Row) => s.bays && s.buffers),
  );
  assert(layout, "装载模型缺少缓存和工位关系");
  const parts = new Map<string, Row>();
  const docks = new Map<string, string>();
  const devices = new Map<string, Row>(
    b.devices.map((d: Row) => [d.instance_id, d]),
  );
  const order: Row[] = [];
  const bays = new Map<Row, string[]>();
  for (const [i, p] of b.process.task.pallets.entries()) {
    const batch = jobs.filter((x: Row) => x.batches.includes(i + 1));
    const bay = batch[0].target.split(".")[0];
    const side = layout.sides.find(
      (s: Row) => s.robot === batch[0].device && s.bays.includes(bay),
    );
    assert(
      side &&
        batch.every(
          (t: Row) => t.device === side.robot && t.target === batch[0].target,
        ),
      "工位分配不一致",
    );
    if (!order.includes(side)) order.push(side);
    const seq = bays.get(side) ?? [];
    if (!seq.includes(bay)) seq.push(bay);
    bays.set(side, seq);
    docks.set(p.id, bay);
    let cursor = 0;
    for (const t of batch) {
      assert(t.units % t.grip_size === 0, "抓取组与数量不符");
      const buffer = t.source.split(".")[0];
      assert(
        side.buffers.includes(buffer) || side.magazine === buffer,
        "抓取工位与取料侧不符",
      );
      for (let j = 0; j < t.units; j++) {
        const item = p.items[cursor++];
        const device = devices.get(item.material);
        assert(
          device && device.prototype_ref === t.subject,
          "订单物料模板不一致",
        );
        device.initial_supply =
          side.magazine === buffer ? side.magazine : side.source;
        parts.set(item.material, { ...t, buffer, bay });
      }
    }
    assert(cursor === p.items.length, "部分物料未分配工序");
    audit.push({
      kind: "grouped_load",
      pallet: p.id,
      robot: side.robot,
      bay,
      inputs: batch.map((t: Row) => t.source),
    });
  }
  assert(order.length === layout.sides.length, "上料侧覆盖不完整");
  layout.sides = order;
  for (const side of order) {
    assert(bays.get(side)?.length === side.bays.length, "有工位未绑定");
    side.bays = bays.get(side);
  }
  const ids = new Map<string, string>();
  visit(b.process.body, (cmd) => {
    if (cmd.kind !== "invoke") return;
    const f = cmd.payload?.kwargs;
    const obj = cmd.arguments?.subject_id?.args?.[0]?.name;
    const field = cmd.arguments?.target;
    const pick = parts.get(f?.material?.name);
    if (cmd.behavior === "pick_and_place" && pick) {
      cmd.device.name = pick.device;
      cmd.payload.args[0].value = pick.device + "." + cmd.behavior;
      f.source.base.name = pick.buffer;
      f.source.field = pick.source.split(".")[1];
    } else if (
      cmd.behavior === "transport_to_position" &&
      field?.kind === "field"
    ) {
      const feed = parts.get(obj);
      if (
        feed &&
        layout.sides.some((s: Row) => s.buffers.includes(cmd.device.name))
      ) {
        cmd.device.name = feed.buffer;
        field.base.name = feed.buffer;
      } else if (
        docks.has(obj) &&
        layout.sides.some((s: Row) => s.bays.includes(cmd.device.name))
      ) {
        cmd.device.name = docks.get(obj);
        field.base.name = docks.get(obj);
      }
    }
    ids.set(cmd.id, cmd.device.name);
  });
  for (const call of b.calls)
    if (ids.has(call.node)) call.device = ids.get(call.node);
}

export function inject(b: Row, q: Row) {
  const audit: Row[] = [];
  const device = (id: string) => {
    const d = b.devices.find((v: Row) => v.instance_id === id);
    assert(d, "工作台缺少设备 " + id);
    return d;
  };
  const change = q.change;
  if (change) {
    const { parameter, target, value } = change;
    if (parameter === "base_world_x_delta_m") {
      const d = device(target);
      const geom = d.geometry;
      geom.world_position[0] += value;
      for (const p of [geom.bounds.min, geom.bounds.max]) p[0] += value;
      for (const [id, l] of Object.entries<Row>(d.locations))
        if (l.reference === "robot_rest_pose" || id === target + ".home")
          l.position[0] += value;
      assert(d.locations[target + ".home"], "基座变更时未找到对应的回零位");
      audit.push({
        kind: parameter,
        device: target,
        position: geom.world_position,
      });
    } else if (parameter === "body_height_m") {
      const material = b.devices.filter(
        (v: Row) => v.prototype_ref === target || v.instance_id === target,
      );
      assert(material.length > 0, "物料没有实体");
      for (const d of material) {
        const box = d.geometry.bounds;
        box.size[1] = value;
        box.max[1] = box.min[1] + value;
        d.parameters.height_m = value;
      }
      audit.push({
        kind: parameter,
        ids: material.map((v: Row) => v.instance_id),
        value,
      });
    } else if (parameter === "stroke_upper_limit_m") {
      const spec = device(target).contract.type_specific_contract;
      for (const model of [spec.simulation, spec.rail_motion])
        model.limits_m[1] = value;
      audit.push({ kind: parameter, value });
    } else if (parameter === "passage_width_m") {
      const layout = b.environment.find((v: Row) => v.nav);
      if (layout) layout.nav.obstacles.push(...change.blocks);
      audit.push({ kind: parameter, value, blocks: change.blocks });
    } else
      assert(
        parameter === "handoff_world_y_yaw_center_delta_deg",
        "无法注入的变体 " + parameter,
      );
  }
  for (const bind of q.bindings) {
    const ref = bind.reference;
    if (bind.sorting) {
      assert(
        b.sorting_station.support_device === bind.controller,
        "停靠带标定不一致",
      );
      b.sorting_station.position_m = bind.position_m;
      audit.push({
        kind: "sorting",
        ref,
        position_m: b.sorting_station.position_m,
      });
    } else {
      const loc = device(bind.controller).locations[ref];
      assert(loc && loc.frame === "scene_world_m", "工艺坐标系错误 " + ref);
      loc.position = bind.position_m;
      if (bind.orientation_xyzw)
        loc.material_pose.orientation_quaternion = bind.orientation_xyzw;
      audit.push({
        kind: bind.kind,
        ref,
        position_m: loc.position,
        quaternion: loc.material_pose?.orientation_quaternion,
      });
    }
  }
  applyAxes(b, q, audit);
  applyBins(b, q, audit);
  bindStock(b, q, audit);
  bindGroupedLoads(b, q, audit);
  if (q.push.length) {
    const actuator = q.operations.find(
      (t: Row) => t.op === "load_slot",
    )?.device;
    let next = 0;
    visit(b.process.body, (call) => {
      if (
        call.kind !== "invoke" ||
        call.behavior !== "move_to_position" ||
        call.device.name !== actuator
      )
        return;
      const arg = call.arguments?.position_m?.args?.[0];
      assert(arg?.kind === "literal", "推板指令缺少长度参数");
      if (arg.value !== 0) {
        assert(next < q.push.length, "推板指令超过排数");
        arg.value = q.push[next++];
      }
    });
    assert(next === q.push.length, "行程注入未覆盖全部推排");
  }
  return audit;
}

export function compiledBindings(runtime: Row, q: Row, audit: Row[]) {
  const cfg = runtime.layerPackaging;
  if (
    cfg &&
    q.operations.some((t: Row) => t.op === "load_slot" && t.grip_size)
  ) {
    cfg.bufferOrder = "by_group";
    cfg.plans.forEach((p: Row, i: number) => {
      const ops = q.operations.filter(
        (t: Row) =>
          t.op === "load_slot" && t.grip_size && t.batches.includes(i + 1),
      );
      const releases = ops.flatMap((t: Row) =>
        Array(t.units / t.grip_size).fill(t),
      );
      assert(releases.length === p.groups.length, "抓取组数不一致");
      p.groups.forEach((g: Row, j: number) => {
        const op = releases[j];
        assert(
          g.ids.length === op.grip_size &&
            cfg.sides[p.lane].robot === op.device &&
            p.bay === op.target.split(".")[0],
          "编译后的装载目标不一致",
        );
        g.source = op.source;
      });
    });
  }
  if (q.change?.parameter === "passage_width_m") {
    const map = runtime.sheetCutting?.nav;
    if (map) map.obstacles.push(...q.change.blocks);
    assert(
      map || runtime.bundle.environment.some((v: Row) => v.nav?.obstacles),
      "导航障碍未注入",
    );
  }
  if (runtime.warehouse && q.change?.parameter === "body_height_m") {
    for (const item of runtime.warehouse.materials.values()) {
      assert(
        Math.abs(item.size[1] - q.change.value) < 1e-6,
        "载荷包围体高度未更新",
      );
    }
  }
  if (q.push.length) {
    const strokes = runtime.rowLoading?.strokes;
    if (strokes) {
      assert(
        q.push.length === strokes.length &&
          strokes.every(
            (s: number, i: number) => Math.abs(q.push[i] - s) < 0.002,
          ),
        "执行推程与几何推程不符",
      );
      audit.push({ kind: "strokes", values: strokes });
    }
  }
}
