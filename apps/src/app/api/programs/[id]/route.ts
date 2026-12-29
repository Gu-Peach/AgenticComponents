import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { z } from "zod";
import { safe } from "@/server/jobs";

export const runtime = "nodejs";
const run = promisify(execFile);
export async function GET(
  req: Request,
  ctx: { params: Promise<{ id: string }> },
) {
  return safe(req, async () => {
    const id = z
      .string()
      .regex(/^S[0-9]{2}$/)
      .parse((await ctx.params).id);
    const hash = z
      .string()
      .regex(/^[0-9a-f]{64}$/)
      .parse(new URL(req.url).searchParams.get("hash"));
    try {
      const { stdout } = await run(
        /*turbopackIgnore: true*/ process.env.AC_PYTHON || "python",
        ["-B", "-X", "utf8", "-m", "algorithms.verification.st", id, hash],
        {
          encoding: "utf8",
          windowsHide: true,
          timeout: 30000,
          maxBuffer: 16000000,
        },
      );
      return new Response(stdout, {
        headers: {
          "Content-Type": "application/json",
          "Cache-Control": "no-store",
        },
      });
    } catch {
      return Response.json(
        { error: "未能生成该版本的 ST，请检查场景摘要及控制节点支持范围" },
        { status: 422 },
      );
    }
  });
}
