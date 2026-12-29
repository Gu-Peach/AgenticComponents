import { safe, snapshot, upload } from "@/server/jobs";
export const runtime = "nodejs";
export async function POST(req: Request) {
  return safe(req, () => snapshot(req));
}

export async function PUT(req: Request) {
  return safe(req, () => upload(req));
}
