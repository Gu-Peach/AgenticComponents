import { safe, events } from "@/server/jobs";
export const runtime = "nodejs";
export async function GET(
  req: Request,
  ctx: { params: Promise<{ id: string }> },
) {
  return safe(req, async () => events(req, (await ctx.params).id));
}
