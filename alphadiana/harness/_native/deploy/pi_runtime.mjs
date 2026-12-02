// Shared native Pi request policy. No task-specific instructions or evaluator access.
// Context budgeting follows the public vLLM tokenize/chat rendering contract.
import { findPackageJSON } from "node:module";
import { dirname, join } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { pathToFileURL } from "node:url";

const TRANSIENT_TOKENIZER_STATUS = new Set([408, 429, 500, 502, 503, 504]);
// Use Pi's default maximum provider Retry-After interval for the separate
// tokenizer request. A larger server delay stops the attempt, not an early retry.
const MAX_TOKENIZER_DELAY_MS = 60_000;
// One tokenizer attempt that exceeds this (runtime_settings.tokenize_timeout_s) is
// retried as transient. Caller cancellation still stops it and is never retried.
const DEFAULT_TOKENIZER_ATTEMPT_MS = 60_000;
const DEFAULT_TOKENIZER_RETRIES = 2;

class TokenizationError extends Error {}

// The prompt was counted, but it no longer fits the declared context window.
class ContextExhaustedError extends TokenizationError {
  constructor(count, window) {
    super(`Prompt of ${count} tokens exhausts the ${window}-token context window`);
    this.prompt_tokens = count;
    this.context_window = window;
  }
}

function checkTokenizationCancellation(signal) {
  if (signal?.aborted) throw new TokenizationError("Context tokenization cancelled");
}

function retryAfterMs(headers) {
  const value = headers.get("retry-after")?.trim();
  if (!value) return null;
  if (/^\d+$/.test(value)) return Number(value) * 1000;
  const date = Date.parse(value);
  return Number.isFinite(date) ? Math.max(0, date - Date.now()) : null;
}

async function tokenize(url, request, retries, signal, attemptMs) {
  for (let attempt = 0; ; attempt++) {
    checkTokenizationCancellation(signal);
    let failure;
    let retryDelay;
    const timeout = AbortSignal.timeout(attemptMs);
    const attemptSignal = signal ? AbortSignal.any([signal, timeout]) : timeout;
    try {
      const response = await fetch(url, { ...request, signal: attemptSignal });
      if (response.ok) {
        const counts = await response.json();
        checkTokenizationCancellation(signal);
        return { counts, attempts: attempt + 1 };
      }
      failure = `Context tokenization failed: HTTP ${response.status}`;
      void response.body?.cancel().catch(() => {});
      if (!TRANSIENT_TOKENIZER_STATUS.has(response.status)) throw new TokenizationError(failure);
      retryDelay = retryAfterMs(response.headers);
    } catch (error) {
      checkTokenizationCancellation(signal);
      if (error instanceof TokenizationError) throw error;
      if (timeout.aborted) {
        failure = `Context tokenization attempt timed out after ${attemptMs} ms`;
      } else if (!(error instanceof TypeError)) {
        throw new TokenizationError("Context tokenization returned an invalid response");
      } else {
        // Node fetch also rejects with TypeError if a response body loses its
        // connection. By contrast, a fully received invalid JSON body fails closed.
        failure = "Context tokenization connection failed";
      }
    }
    if (attempt >= retries) throw new TokenizationError(failure);
    if (retryDelay > MAX_TOKENIZER_DELAY_MS) {
      throw new TokenizationError(`${failure}; Retry-After exceeds the tokenizer retry limit`);
    }
    try {
      await sleep(retryDelay ?? Math.min(1000 * 2 ** attempt, MAX_TOKENIZER_DELAY_MS),
        undefined, { signal });
    } catch (error) {
      checkTokenizationCancellation(signal);
      throw error;
    }
  }
}

function omitEmptyTools(payload) {
  if (!Array.isArray(payload.tools) || payload.tools.length !== 0) return payload;
  // Pi leaves an empty list after reserving final delivery; vLLM rejects it.
  const ready = { ...payload };
  delete ready.tools;
  delete ready.tool_choice;
  return ready;
}

export async function preparePayload(payload, context, settings, kind, signal) {
  checkTokenizationCancellation(signal);
  const model = context.model;
  if (model?.api !== "openai-completions" || model.contextWindow !== settings.context_window) {
    throw new Error("Runtime settings require the declared OpenAI chat context window");
  }
  const ready = structuredClone(omitEmptyTools(payload));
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
  let attempts = 0;
  const countInput = async () => {
    const result = await tokenize(new URL("/tokenize", model.baseUrl), {
      method: "POST", headers, body: JSON.stringify(body),
    }, settings.tokenize_retries ?? DEFAULT_TOKENIZER_RETRIES, signal,
    settings.tokenize_timeout_s == null ? DEFAULT_TOKENIZER_ATTEMPT_MS
      : Math.ceil(settings.tokenize_timeout_s * 1000));
    attempts += result.attempts;
    const { count, max_model_len: capacity } = result.counts ?? {};
    if (!Number.isSafeInteger(count) || count < 1 ||
        !Number.isSafeInteger(capacity) || capacity < settings.context_window) {
      throw new TokenizationError("Invalid token count or insufficient serving context capacity");
    }
    if (count >= settings.context_window) throw new ContextExhaustedError(count, settings.context_window);
    return count;
  };
  let count = await countInput();
  if (kind === "generation") {
    // This request-local notice is not stored in Pi's dialogue. Count it before
    // admitting generation; its numbers explicitly describe the input before it.
    const notice = { role: "user", content:
      `[Diana token budget] Context window: ${settings.context_window} tokens. ` +
      `Input before this notice: ${count} tokens. ` +
      `Remaining context before this notice: ${settings.context_window - count} tokens. ` +
      "This response, including reasoning, must fit the remaining context after accounting for this notice. " +
      "There is no separate cumulative solve output-token cap. " +
      "These counts are refreshed for each request, including after context compaction." };
    ready.messages.push(notice);
    body.messages.push(notice);
    count = await countInput();
  }
  const remaining = settings.context_window - count;
  const key = ready.max_completion_tokens != null ? "max_completion_tokens" : "max_tokens";
  const requested = ready[key];
  ready[key] = kind === "compaction" && Number.isSafeInteger(requested)
    ? Math.min(requested, remaining) : remaining;
  if (ready[key] < 1) throw new Error("No output context remains");
  const budget = { kind, prompt_tokens: count, max_tokens: ready[key],
    context_window: settings.context_window, sampling: settings.sampling, reasoning: settings.reasoning,
    tokenize_attempts: attempts };
  process.stderr.write(`DIANA_RUNTIME_BUDGET ${JSON.stringify(budget)}\n`);
  return ready;
}

export default async function runtimeExtension(pi, settings, sdkPath) {
  if (!settings) {
    pi.on("before_provider_request", (event, context) => {
      if (context.model?.api === "openai-completions") return omitEmptyTools(event.payload);
    });
    return;
  }
  let failed = false;
  const fail = (context, error, kind) => {
    failed = true;
    // Only an ordinary request that no longer fits is the method's own context
    // stop; a summary request keeps the tokenizer stage.
    const exhausted = kind === "generation" && error instanceof ContextExhaustedError;
    const stage = exhausted ? "context_exhausted"
      : error instanceof TokenizationError ? "tokenize" : "execution";
    if (exhausted) {
      process.stderr.write(`DIANA_RUNTIME_CONTEXT_EXHAUSTED ${JSON.stringify({
        prompt_tokens: error.prompt_tokens, context_window: error.context_window })}\n`);
    }
    process.stderr.write(`DIANA_RUNTIME_FAILURE ${stage}\n`);
    context.abort();
  };
  pi.on("before_provider_request", async (event, context) => {
    if (failed) { context.abort(); throw new Error("Runtime request preparation previously failed"); }
    // Pi can still enter this hook with the turn already cancelled. Its aborted
    // signal prevents transport; no tokenization or preparation failure occurred.
    if (context.signal?.aborted) return;
    try { return await preparePayload(event.payload, context, settings, "generation", context.signal); }
    catch (error) { fail(context, error, "generation"); throw error; }
  });
  const sdkURL = pathToFileURL(join(sdkPath, "dist/index.js"));
  const { compact } = await import(sdkURL);
  const aiManifest = findPackageJSON("@earendil-works/pi-ai", sdkURL);
  if (!aiManifest) throw new Error("Pinned Pi model dependency is missing");
  const { streamSimple } = await import(pathToFileURL(join(dirname(aiManifest), "dist/compat.js")));
  pi.on("session_before_compact", async (event, context) => {
    if (failed) return { cancel: true };
    let preparationFailure;
    try {
      const auth = await context.modelRegistry.getApiKeyAndHeaders(context.model);
      if (!auth.ok) throw new Error("Compaction credential is unavailable");
      const result = await compact(event.preparation, context.model, auth.apiKey, auth.headers,
        event.customInstructions, event.signal, settings.reasoning,
        (model, messages, options) => streamSimple(model, messages, {
          ...options, providerRetry: { maxRetries: 0 },
          onPayload: async (payload) => {
            try {
              if (preparationFailure) throw preparationFailure;
              return await preparePayload(payload, context, settings, "compaction", event.signal);
            } catch (error) {
              preparationFailure = error;
              // Pi retries failed model streams, but tokenizer retries have
              // already completed. Don't turn one into another model retry.
              throw new Error("Diana compaction request preparation failed");
            }
          },
          onResponse: options?.onResponse,
        }), auth.env,
        { enabled: true, maxRetries: settings.transient_retries,
          baseDelayMs: 1000, provider: { maxRetries: 0 } });
      if (preparationFailure) throw preparationFailure;
      return { compaction: result };
    } catch (error) {
      fail(context, preparationFailure ?? error, "compaction");
      return { cancel: true };
    }
  });
}
