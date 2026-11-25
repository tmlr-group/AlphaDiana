import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const ERROR = "dianaMcpToolError";
const NUDGE =
  "The robot episode is still running. Continue acting with the robot tools, " +
  "and call finish when the task is done or you cannot make further progress.";

export default async function (pi: ExtensionAPI) {
  const settings = JSON.parse(process.env.DIANA_MCP_TOOL_SESSION ?? "null");
  if (!settings || typeof settings.endpoint !== "string" || typeof settings.key !== "string") {
    throw new Error("Diana MCP task endpoint is missing");
  }
  const request = async (path: string, body?: unknown) => {
    const reply = await fetch(settings.endpoint + path, {
      method: body === undefined ? "GET" : "POST",
      headers: { Authorization: "Bearer " + settings.key, "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(settings.timeout_ms),
    });
    if (!reply.ok) throw new Error("Diana MCP endpoint returned HTTP " + reply.status);
    return await reply.json() as any;
  };
  // Continue nudges: a turn that ends without a tool call before the episode
  // ends is answered with one neutral follow-up, up to N consecutive times.
  const maxNudges = Number.isInteger(settings.continue_nudges) ? settings.continue_nudges : 0;
  let calls = 0, consecutiveNudges = 0, episodeEnded = false;
  const catalog = await request("/tools");
  if (!Array.isArray(catalog.tools)) throw new Error("Invalid Diana MCP catalog");
  const names = catalog.tools.map((tool: any) => tool.name);
  for (const tool of catalog.tools) {
    pi.registerTool({
      name: tool.name, label: tool.name, description: tool.description,
      parameters: tool.inputSchema as any,
      async execute(callId: string, args: unknown) {
        const reply = await request("/call", { call_id: callId, name: tool.name, arguments: args });
        calls += 1;
        consecutiveNudges = 0;
        if (tool.name === "finish") episodeEnded = true;
        for (const block of reply.result?.content ?? []) {
          if (block?.type !== "text") continue;
          try {
            const payload = JSON.parse(block.text);
            if (payload?.environment_terminated === true) episodeEnded = true;
          } catch { /* ordinary tool text */ }
        }
        if (reply.remaining_calls === 0) pi.setActiveTools([]);
        const result = reply.result;
        if (reply.error) return {
          content: [{ type: "text" as const, text: "Diana tool request failed: " + reply.error }],
          details: { [ERROR]: true },
        };
        const content = (result.content ?? []).map((block: any) =>
          block.type === "text" || block.type === "image"
            ? block : { type: "text", text: JSON.stringify(block) });
        return { content, details: { [ERROR]: Boolean(result.isError),
          mcpStructuredContent: result.structuredContent } };
      },
    });
  }
  // Operator-listed Pi built-in tools stay active beside the MCP grants.
  const native: string[] = Array.isArray(settings.native_tools) ? settings.native_tools : [];
  const activate = async () => {
    pi.setActiveTools([...names, ...native]);
    const active = pi.getActiveTools();
    const expected = [...names, ...native];
    if (active.length !== expected.length || expected.some((name: string) => !active.includes(name))) {
      throw new Error("Pi active tools do not match task grants");
    }
    const definitions = pi.getAllTools();
    const registered = new Map(definitions.map(tool => [tool.name, tool]));
    if (registered.size !== definitions.length) throw new Error("Pi tool registration is ambiguous");
    const tools = names.map((name: string) => {
      const tool = registered.get(name);
      if (!tool) throw new Error("Pi tool registration is missing");
      return { name: tool.name, description: tool.description, inputSchema: tool.parameters };
    });
    await request("/ready", { tool_ids: names, tools });
  };
  pi.on("session_start", activate);
  if (maxNudges > 0) {
    pi.on("agent_end", async (event: any) => {
      const last = [...event.messages].reverse().find((message: any) => message.role === "assistant");
      // Only a model-ended turn is nudged; aborts, errors and timeouts stop.
      if (episodeEnded || !last || !["stop", "length"].includes(last.stopReason)) return;
      if (consecutiveNudges >= maxNudges) return;
      consecutiveNudges += 1;
      await request("/nudge", { consecutive: consecutiveNudges, after_calls: calls });
      pi.sendUserMessage(NUDGE, { deliverAs: "followUp", expandPromptTemplates: false });
    });
  }
  const keepImages = settings.image_history_messages;
  if (keepImages !== undefined && keepImages !== null) {
    if (!Number.isInteger(keepImages) || keepImages < 1) {
      throw new Error("image_history_messages must be a positive integer");
    }
    // Only the newest image-bearing messages keep their pixels in the provider
    // request; older images become a text placeholder. Pi's own log is unchanged.
    const hasImages = (message: any) =>
      Array.isArray(message?.content) && message.content.some((block: any) => block?.type === "image");
    const withoutImages = (message: any) => ({
      ...message,
      content: message.content.map((block: any) =>
        block?.type === "image" ? { type: "text", text: "[earlier image omitted]" } : block),
    });
    pi.on("context", (event: any) => {
      let remaining = keepImages;
      const messages = [...event.messages];
      for (let index = messages.length - 1; index >= 0; index -= 1) {
        if (!hasImages(messages[index])) continue;
        if (remaining > 0) remaining -= 1;
        else messages[index] = withoutImages(messages[index]);
      }
      return { messages };
    });
  }
  pi.on("tool_result", (event: any) => event.details?.[ERROR] ? { isError: true } : undefined);
}
