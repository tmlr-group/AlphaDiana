import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const ERROR = "dianaMcpToolError";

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
  const catalog = await request("/tools");
  if (!Array.isArray(catalog.tools)) throw new Error("Invalid Diana MCP catalog");
  const names = catalog.tools.map((tool: any) => tool.name);
  for (const tool of catalog.tools) {
    pi.registerTool({
      name: tool.name, label: tool.name, description: tool.description,
      parameters: tool.inputSchema as any,
      async execute(callId: string, args: unknown) {
        const reply = await request("/call", { call_id: callId, name: tool.name, arguments: args });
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
  const activate = async () => {
    pi.setActiveTools(names);
    const active = pi.getActiveTools();
    if (active.length !== names.length || names.some((name: string) => !active.includes(name))) {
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
  pi.on("tool_result", (event: any) => event.details?.[ERROR] ? { isError: true } : undefined);
}
