import { body, safe, runtimeEvents } from "@/server/jobs";
export const runtime = "nodejs";
export async function POST(
  req: Request,
  ctx: { params: Promise<{ id: string }> },
) {
  return safe(req, async () =>
    runtimeEvents((await ctx.params).id, await body(req)),
  );
}
