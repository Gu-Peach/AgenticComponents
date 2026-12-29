/** Own only the Next process we start. On Windows a shell wrapping `npm start`
 * can otherwise keep Playwright waiting after the last browser has closed. */
import { spawn } from "node:child_process";
import { once } from "node:events";
import { setTimeout as pause } from "node:timers/promises";
import { fileURLToPath } from "node:url";

const cwd = fileURLToPath(new URL("../", import.meta.url));
const host = "127.0.0.1",
  port = "3011";
const origin = "http://" + host + ":" + port;
const args = process.argv.slice(2);
function start(argv, env = process.env) {
  return spawn(process.execPath, argv, {
    cwd,
    env,
    stdio: "inherit",
    windowsHide: true,
  });
}
async function available() {
  try {
    const response = await fetch(origin, { signal: AbortSignal.timeout(2500) });
    return (
      response.ok && (await response.text()).includes("Agentic Components")
    );
  } catch {
    return false;
  }
}
let server, tests;
function cleanup() {
  for (const child of [tests, server])
    if (child && child.exitCode === null && !child.killed) child.kill();
}
process.once("exit", cleanup);
for (const signal of ["SIGINT", "SIGTERM"])
  process.once(signal, () => {
    cleanup();
    process.exitCode = signal === "SIGINT" ? 130 : 143;
  });
try {
  if (!args.some((a) => ["--list", "--help", "-h", "--version"].includes(a))) {
    if (await available()) {
      if (process.env.CI) throw Error("CI 需要独占 " + origin);
    } else {
      server = start([
        "node_modules/next/dist/bin/next",
        "start",
        "--hostname",
        host,
        "--port",
        port,
      ]);
      const deadline = Date.now() + 60000;
      while (!(await available())) {
        if (Date.now() > deadline || server.exitCode !== null || server.killed)
          throw Error("测试工作台启动失败，请先构建并检查端口 " + port);
        await pause(250);
      }
    }
  }
  tests = start(["node_modules/@playwright/test/cli.js", "test", ...args], {
    ...process.env,
    AC_MANAGED_TEST_SERVER: "1",
  });
  const [code] = await once(tests, "exit");
  process.exitCode = process.exitCode || code || 0;
  if (code === null && !process.exitCode) process.exitCode = 1;
} finally {
  cleanup();
}
