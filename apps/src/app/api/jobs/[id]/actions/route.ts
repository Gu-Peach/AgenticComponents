import { body, safe, action } from "@/server/jobs";
export const runtime = "nodejs";
export async function POST(
  req: Request,
  ctx: { params: Promise<{ id: string }> },
) {
  return safe(req, async () => action((await ctx.params).id, await body(req)));
}
