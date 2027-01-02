/** JSON carried by SSE. UTF-8 code points, CRLF and data records may all span chunks. */
export async function* dataFrames(
  body: ReadableStream<Uint8Array>,
  limit = 4_000_000,
) {
  const reader = body.getReader(),
    decoder = new TextDecoder();
  let pending = "",
    size = 0,
    fields: string[] = [];
  try {
    for (;;) {
      const { value, done } = await reader.read();
      size += value?.byteLength ?? 0;
      if (size > limit) throw Error("流式响应超出限制");
      pending += decoder.decode(value, { stream: !done });
      if (done) pending += "\n\n";
      let i;
      while ((i = pending.indexOf("\n")) >= 0) {
        const line = pending.slice(0, i).replace(/\r$/, "");
        pending = pending.slice(i + 1);
        if (!line) {
          if (fields.length) {
            const data = fields.join("\n");
            fields = [];
            if (data) yield data;
          }
        } else if (line.startsWith("data:"))
          fields.push(line.slice(5).replace(/^ /, ""));
      }
      if (done) break;
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
