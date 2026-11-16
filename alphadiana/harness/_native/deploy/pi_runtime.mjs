// Shared native Pi request policy. No task-specific instructions or evaluator access.
// Context budgeting follows the public vLLM tokenize/chat rendering contract.
import { findPackageJSON } from "node:module";
import { dirname, join } from "node:path";
import { pathToFileURL } from "node:url";

export async function preparePayload(payload, context, settings, kind, signal) {
  const model = context.model;
  if (model?.api !== "openai-completions" || model.contextWindow !== settings.context_window) {
    throw new Error("Runtime settings require the declared OpenAI chat context window");
  }
  const ready = structuredClone(payload);
  Object.assign(ready, settings.sampling);
  delete ready.reasoning_effort;
  ready.chat_template_kwargs = { ...(ready.chat_template_kwargs || {}),
    enable_thinking: true, preserve_thinking: true, reasoning_effort: settings.reasoning };
  if (ready.truncate_prompt_tokens != null || ready.max_tokens != null && ready.max_completion_tokens != null) {
    throw new Error("Runtime settings forbid truncation or conflicting output caps");
  }
  const auth = await context.modelRegistry.getApiKeyAndHeaders(model);
  if (!auth.ok) throw new Error("Runtime provider credential is unavailable");
  const headers = new Headers(auth.headers);
  headers.set("Content-Type", "application/json");
  headers.set("Authorization", `Bearer ${auth.apiKey}`);
  const messages = ready.messages.map((message) => {
    const value = structuredClone(message);
    if (value.reasoning_content != null) {
      value.reasoning = value.reasoning_content;
      delete value.reasoning_content;
    }
    return value;
  });
  const body = { model: ready.model, messages, add_generation_prompt: true,
    chat_template_kwargs: ready.chat_template_kwargs };
  for (const key of ["tools", "tool_choice", "mm_processor_kwargs"]) {
    if (ready[key] != null) body[key] = ready[key];
  }
  const response = await fetch(new URL("/tokenize", model.baseUrl), {
    method: "POST", headers, body: JSON.stringify(body), signal,
  });
  if (!response.ok) throw new Error(`Context tokenization failed: HTTP ${response.status}`);
  const { count, max_model_len: capacity } = await response.json();
  if (!Number.isSafeInteger(count) || count < 1 || count >= settings.context_window ||
      !Number.isSafeInteger(capacity) || capacity < settings.context_window) {
    throw new Error("Invalid token count or insufficient serving context capacity");
  }
  const remaining = settings.context_window - count;
  const key = ready.max_completion_tokens != null ? "max_completion_tokens" : "max_tokens";
  const requested = ready[key];
  ready[key] = kind === "compaction" && Number.isSafeInteger(requested)
    ? Math.min(requested, remaining) : remaining;
  if (ready[key] < 1) throw new Error("No output context remains");
  const budget = { kind, prompt_tokens: count, max_tokens: ready[key],
    context_window: settings.context_window, sampling: settings.sampling, reasoning: settings.reasoning };
  process.stderr.write(`DIANA_RUNTIME_BUDGET ${JSON.stringify(budget)}\n`);
  return ready;
}

export default async function runtimeExtension(pi, settings, sdkPath) {
  let failed = false;
  const fail = (context, error) => {
    failed = true;
    process.stderr.write(`DIANA_RUNTIME_FAILURE ${String(error?.message || error)}\n`);
    context.abort();
  };
  pi.on("before_provider_request", async (event, context) => {
    if (failed) { context.abort(); throw new Error("Runtime request preparation previously failed"); }
    try { return await preparePayload(event.payload, context, settings, "generation"); }
    catch (error) { fail(context, error); throw error; }
  });
  const sdkURL = pathToFileURL(join(sdkPath, "dist/index.js"));
  const { compact } = await import(sdkURL);
  const aiManifest = findPackageJSON("@earendil-works/pi-ai", sdkURL);
  if (!aiManifest) throw new Error("Pinned Pi model dependency is missing");
  const { streamSimple } = await import(pathToFileURL(join(dirname(aiManifest), "dist/compat.js")));
  pi.on("session_before_compact", async (event, context) => {
    try {
      const auth = await context.modelRegistry.getApiKeyAndHeaders(context.model);
      if (!auth.ok) throw new Error("Compaction credential is unavailable");
      const result = await compact(event.preparation, context.model, auth.apiKey, auth.headers,
        event.customInstructions, event.signal, settings.reasoning,
        (model, messages, options) => streamSimple(model, messages, {
          ...options, providerRetry: { maxRetries: 0 },
          onPayload: (payload) => preparePayload(payload, context, settings, "compaction", event.signal),
          onResponse: options?.onResponse,
        }), auth.env,
        { enabled: true, maxRetries: settings.transient_retries,
          baseDelayMs: 1000, provider: { maxRetries: 0 } });
      return { compaction: result };
    } catch (error) { fail(context, error); return { cancel: true }; }
  });
}
