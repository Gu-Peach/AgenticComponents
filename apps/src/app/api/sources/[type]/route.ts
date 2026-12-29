import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import catalog from "@/devices/catalog.json";

export const runtime = "nodejs";
export async function GET(
  _request: Request,
  context: { params: Promise<{ type: string }> },
) {
  const { type } = await context.params;
  if (!Object.hasOwn(catalog.devices, type))
    return Response.json({ error: "未登记设备行为脚本" }, { status: 404 });
  try {
    const bytes = await readFile(
      join(process.cwd(), "src", "devices", type, "behavior.ts"),
    );
    return Response.json(
      {
        hash: createHash("sha256").update(bytes).digest("hex"),
        text: bytes.toString("utf8"),
      },
      { headers: { "Cache-Control": "no-store" } },
    );
  } catch {
    return Response.json(
      { error: "该版本没有可查看的行为源码" },
      { status: 404 },
    );
  }
}
