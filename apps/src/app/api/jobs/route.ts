import { body, safe, submit, requestBudget } from "@/server/jobs";
export const runtime = "nodejs";
export async function GET(req: Request) {
  return safe(req, requestBudget);
}
export async function POST(req: Request) {
  return safe(req, async () => submit(await body(req)));
}
