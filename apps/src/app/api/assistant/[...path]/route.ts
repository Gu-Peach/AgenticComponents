import { allowed } from "@/server/jobs";
import { handle } from "@/server/assistant/service";
import { publicError } from "@/server/assistant/loop";

export const runtime = "nodejs";
type Route = { params: Promise<{ path: string[] }> };
async function route(req: Request, { params }: Route) {
  if (!allowed(req))
    return Response.json({ error: "只允许同源工作台使用" }, { status: 403 });
  try {
    return await handle(req, (await params).path);
  } catch (e) {
    return Response.json(
      { error: publicError(e) },
      { status: 400, headers: { "Cache-Control": "no-store" } },
    );
  }
}
export { route as GET, route as POST, route as DELETE };
