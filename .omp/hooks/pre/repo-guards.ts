// Runs this checkout's repository PreToolUse guards on OMP tool calls, and injects the
// response contract once per user prompt. The guards stay single-owned in `.agents/hooks/`;
// `.agents/scripts/host_hook.py omp` translates each call into their payload and returns a verdict.
//
// OMP fails closed when a hook throws, so this module catches its own failures (bridge crash,
// timeout, unreadable output) and lets the call through. A guard that must fail closed still
// does: it runs as its own process inside the bridge and exits 2.
import { readFileSync } from "node:fs";
import { join } from "node:path";

const ROOT = join(import.meta.dirname, "..", "..", "..");
const BRIDGE_TIMEOUT_MS = 60_000;

interface ToolCallEvent {
  toolName: string;
  toolCallId: string;
  input: Record<string, unknown>;
}

interface HookContext {
  cwd: string;
  sessionManager: {
    getSessionId(): string;
    getSessionFile(): string | undefined;
  };
}

interface HookApi {
  on(
    event: "tool_call",
    handler: (
      event: ToolCallEvent,
      ctx: HookContext,
    ) => Promise<{ block: true; reason: string } | undefined>,
  ): void;
  on(
    event: "before_agent_start",
    handler: () =>
      | {
          message: {
            customType: string;
            content: string;
            display: boolean;
            attribution: "agent";
          };
        }
      | undefined,
  ): void;
}

async function verdict(
  event: ToolCallEvent,
  ctx: HookContext,
): Promise<{ decision?: string; reason?: string }> {
  const request = {
    tool_name: event.toolName,
    tool_call_id: event.toolCallId,
    tool_input: event.input,
    cwd: ctx.cwd,
    session_id: ctx.sessionManager.getSessionId(),
    session_file: ctx.sessionManager.getSessionFile() ?? null,
  };
  const bridge = Bun.spawn(
    ["python3", join(ROOT, ".agents", "scripts", "host_hook.py"), "omp"],
    {
      cwd: ROOT,
      stdin: new Blob([JSON.stringify(request)]),
      stdout: "pipe",
      stderr: "inherit",
    },
  );
  const timer = setTimeout(() => bridge.kill(), BRIDGE_TIMEOUT_MS);
  try {
    const output = await new Response(bridge.stdout).text();
    const exitCode = await bridge.exited;
    if (exitCode !== 0) throw new Error(`bridge exited ${exitCode}`);
    return JSON.parse(output);
  } finally {
    clearTimeout(timer);
  }
}

// Subagents run in this same process (OMP's in-process executor), so the launch arguments
// seen here are the ones every child session inherits.
const PROFILE_PATH = /(^|[\\/])\.omp[\\/]profiles[\\/][\w.-]+\.ya?ml$/;
let profileChecked = false;

function startedWithProfile(argv: string[]): boolean {
  return argv.some((argument, index) => {
    if (argument === "--config")
      return PROFILE_PATH.test(argv[index + 1] ?? "");
    return (
      argument.startsWith("--config=") &&
      PROFILE_PATH.test(argument.slice("--config=".length))
    );
  });
}

export default function repoGuards(pi: HookApi): void {
  pi.on("tool_call", async (event, ctx) => {
    if (!profileChecked) {
      profileChecked = true;
      if (!startedWithProfile(process.argv))
        return {
          block: true,
          reason:
            "This OMP session started without a config profile. Restart it with " +
            "`omp --config .omp/profiles/<name>.yml` (claude, zai, or gemini); " +
            "child sessions inherit it.",
        };
    }
    try {
      const result = await verdict(event, ctx);
      if (result.decision === "deny")
        return {
          block: true,
          reason: result.reason ?? "Blocked by a repository guard.",
        };
    } catch (error) {
      console.error(`repo-guards: bridge failed, call allowed: ${error}`);
    }
    return undefined;
  });

  pi.on("before_agent_start", () => {
    try {
      return {
        message: {
          customType: "response-contract",
          content: readFileSync(
            join(ROOT, ".agents", "rules", "response-contract.md"),
            "utf8",
          ),
          display: false,
          attribution: "agent",
        },
      };
    } catch (error) {
      console.error(`repo-guards: response contract not injected: ${error}`);
      return undefined;
    }
  });
}
