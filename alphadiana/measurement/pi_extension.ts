import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";

// Filled by the evaluator-owned runtime for exactly one Pi session.  The
// endpoint is a host-local bridge; the Python it launches runs in a separate
// no-network container.
const TOOL_BASE_URL = "__TOOL_BASE_URL__";
const SESSION_TOKEN = "__SESSION_TOKEN__";
const ALLOWED_TOOLS = new Set(["python"]);

async function runPython(code: string): Promise<string> {
  const response = await fetch(`${TOOL_BASE_URL}/tool/python`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Measurement-Session": SESSION_TOKEN,
    },
    body: JSON.stringify({ code }),
  });
  return response.text();
}

async function sendEvent(event: unknown): Promise<void> {
  // Event capture is best effort.  It must never turn a provider/runtime
  // failure into an extension failure, while still preserving the raw event
  // before Pi reports the final result to its parent process.
  try {
    const body = JSON.stringify(event);
    if (body === undefined) return;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 500);
    try {
      await fetch(`${TOOL_BASE_URL}/event`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Measurement-Session": SESSION_TOKEN,
        },
        body,
        signal: controller.signal,
      });
    } finally {
      clearTimeout(timer);
    }
  } catch {
    // The native bridge remains the source of truth when this private
    // telemetry endpoint is unavailable.
  }
}

export default function (pi: ExtensionAPI) {
  // Pi versions shipped in the pinned image expose setActiveTools.  Keep the
  // tool_call guard below as a second enforcement boundary for older builds or
  // a provider that attempts to issue an unregistered native tool call.
  pi.on("session_start", async () => {
    const api = pi as unknown as {
      setActiveTools?: (tools: string[]) => unknown;
    };
    if (typeof api.setActiveTools === "function") {
      await api.setActiveTools(["python"]);
    }
  });

  // Preserve raw completed-message events, including events whose stop reason
  // is "error" and therefore may not survive Pi's normal response adapter.
  pi.on("message_end", async (event) => {
    await sendEvent(event);
  });

  // Pi's native tools remain installed by the image.  The judge may only use
  // this evaluator-owned tool; this callback is the enforcement boundary for
  // the model-facing tool set.
  pi.on("tool_call", async (event) => {
    if (!ALLOWED_TOOLS.has(event.toolName)) {
      return {
        block: true,
        reason: "Only the evaluator-provided restricted Python tool is available.",
      };
    }
  });

  pi.registerTool({
    name: "python",
    label: "Restricted Python",
    description:
      "Run a short Python verifier in an isolated no-network container. " +
      "The variables task, answer, trajectory, answer_type, attachments and " +
      "request contain only the solver-visible judgment request. Assign the " +
      "value you want to inspect to result or print a bounded diagnostic.",
    parameters: Type.Object({
      code: Type.String({
        description:
          "Python verifier source. It cannot access the host or the network.",
      }),
    }),
    async execute(_toolCallId, params) {
      return {
        content: [{ type: "text", text: await runPython(params.code) }],
      };
    },
  });
}
