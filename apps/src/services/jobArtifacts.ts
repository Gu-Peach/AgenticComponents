import { sha256 } from "@/domain/validateGlb";
export async function post<T>(url: string, input: unknown): Promise<T> {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  const answer = await response.json();
  if (!response.ok) throw Error(answer.error || "工作台服务异常");
  return answer;
}
export const artifactURL = (id: string, key: string) =>
  "/api/jobs/" + id + "/artifacts/" + key;
export async function artifactBytes(
  id: string,
  key: string,
  expected?: string,
) {
  const response = await fetch(artifactURL(id, key), { cache: "no-store" });
  if (!response.ok) throw Error("产物不可用 · " + key);
  const bytes = await response.arrayBuffer();
  const hash = await sha256(bytes);
  if (
    hash !== response.headers.get("x-content-sha256") ||
    (expected && hash !== expected)
  )
    throw Error("产物摘要不匹配 · " + key);
  return bytes;
}
export async function artifact<T>(
  id: string,
  key: string,
  expected?: string,
): Promise<T> {
  return JSON.parse(
    new TextDecoder().decode(await artifactBytes(id, key, expected)),
  );
}
