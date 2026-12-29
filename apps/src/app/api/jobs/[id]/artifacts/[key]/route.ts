import { safe, artifact } from "@/server/jobs";
export const runtime = "nodejs";
export async function GET(
  req: Request,
  ctx: { params: Promise<{ id: string; key: string }> },
) {
  return safe(req, async () =>
    artifact((await ctx.params).id, (await ctx.params).key),
  );
}
