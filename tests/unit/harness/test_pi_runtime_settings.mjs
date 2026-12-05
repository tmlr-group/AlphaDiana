// Constructed, network-free request-policy tests (not a model benchmark).
import assert from "node:assert/strict";
import runtimeExtension, { preparePayload } from "../../../alphadiana/harness/_native/deploy/pi_runtime.mjs";
import { createServer } from "node:http";
const settings = { context_window: 262144, reasoning: "xhigh",
  sampling: {temperature: 0, top_p: 1, seed: 7} };
const context = { model: {api: "openai-completions", contextWindow: 262144,
  baseUrl: "http://fixture.invalid/v1"}, modelRegistry: {
    getApiKeyAndHeaders: async () => ({ok: true, apiKey: "fixture", headers: {}}) } };
const payload = {model: "fixture", messages: [{role: "assistant", content: "prior",
  reasoning_content: "reason"}], max_tokens: 4096};
// The ordinary profile only normalizes transport; it needs no SDK or tokenizer.
const ordinaryHandlers = new Map();
await runtimeExtension({on: (name, fn) => ordinaryHandlers.set(name, fn)}, null);
assert.deepEqual([...ordinaryHandlers.keys()], ["before_provider_request"]);
const ordinary = ordinaryHandlers.get("before_provider_request");
const ordinaryPayload = { ...payload, tools: [], tool_choice: "auto" };
const ordinaryOriginal = structuredClone(ordinaryPayload);
assert.deepEqual(ordinary({payload: ordinaryPayload}, context), payload);
assert.deepEqual(ordinaryPayload, ordinaryOriginal);
const advertisedTools = { ...payload, tools: [{type: "function"}], tool_choice: "auto" };
assert.equal(ordinary({payload: advertisedTools}, context), advertisedTools);
assert.equal(ordinary({payload}, context), payload);
assert.equal(ordinary({payload: ordinaryPayload}, {model: {api: "anthropic-messages"}}), undefined);
let count = 100, capacity = 262144, status = 200, body;
const originalFetch = globalThis.fetch;
globalThis.fetch = async (_url, options) => {
  body = JSON.parse(options.body);
  return new Response(JSON.stringify({count, max_model_len: capacity}), {status});
};
const original = structuredClone(payload);
const output = await preparePayload(payload, context, settings, "generation");
assert.deepEqual(payload, original);
assert.equal(output.max_tokens, 262044);
assert.equal(output.seed, 7);
assert.equal(output.temperature, 0);
assert.equal(output.top_p, 1);
assert.equal(output.chat_template_kwargs.reasoning_effort, "xhigh");
assert.equal(output.chat_template_kwargs.preserve_thinking, true);
assert.equal(output.reasoning_effort, undefined);
assert.equal(body.messages[0].reasoning, "reason");
assert.equal(body.messages[0].reasoning_content, undefined);
assert.match(output.messages.at(-1).content, /Context window: 262144 tokens/);
assert.match(output.messages.at(-1).content, /Remaining context before this notice: 262044 tokens/);
assert.match(output.messages.at(-1).content, /including reasoning/);
const toolFree = { ...payload, tools: [], tool_choice: "auto" };
const final = await preparePayload(toolFree, context, settings, "generation");
assert.equal("tools" in final, false);
assert.equal("tool_choice" in final, false);
assert.equal("tools" in body, false);
assert.equal("tool_choice" in body, false);
assert.deepEqual(toolFree.tools, []);
const tool = { type: "function", function: { name: "bash", parameters: {} } };
const withTools = await preparePayload({ ...payload, tools: [tool], tool_choice: "auto" },
  context, settings, "generation");
assert.deepEqual(withTools.tools, [tool]);
assert.equal(withTools.tool_choice, "auto");
const summaryPayload = await preparePayload(payload, context, settings, "compaction");
assert.equal(summaryPayload.max_tokens, 4096);
assert.deepEqual(summaryPayload.messages, payload.messages);
count = 262143;
assert.equal((await preparePayload(payload, context, settings, "compaction")).max_tokens, 1);
count = 262144;
await assert.rejects(preparePayload(payload, context, settings, "generation"));
count = 100; capacity = 131072;
await assert.rejects(preparePayload(payload, context, settings, "generation"));
capacity = 262144; status = 503;
await assert.rejects(preparePayload(payload, context, settings, "generation"), /HTTP 503/);

// A constructed tokenizer counts the final rendered input, including the notice.
// Counts vary with history, so a stale or accumulated reminder cannot pass.
const renderedCount = (messages) => JSON.stringify(messages).length + 100;
const tokenized = [];
globalThis.fetch = async (_url, options) => {
  const request = JSON.parse(options.body);
  tokenized.push(request);
  return Response.json({ count: renderedCount(request.messages), max_model_len: 262144 });
};
for (const content of ["short", "tool output ".repeat(100), "compacted history"]) {
  const input = { ...payload, messages: [{ role: "user", content }] };
  const saved = structuredClone(input);
  const prepared = await preparePayload(input, context, settings, "generation");
  const beforeNotice = renderedCount(input.messages);
  assert.match(prepared.messages.at(-1).content,
    new RegExp(`Remaining context before this notice: ${262144 - beforeNotice} tokens`));
  assert.equal(prepared.max_tokens, 262144 - renderedCount(prepared.messages));
  assert.ok(prepared.max_tokens < 262144 - beforeNotice);
  assert.equal(prepared.messages.filter(m => m.content.startsWith("[Diana token budget]")).length, 1);
  assert.deepEqual(tokenized.at(-1).messages, prepared.messages);
  assert.deepEqual(input, saved);
}
assert.equal(tokenized.length, 6);
let nearLimitCalls = 0;
globalThis.fetch = async () => Response.json({
  count: ++nearLimitCalls === 1 ? 262140 : 262150, max_model_len: 262144,
});
await assert.rejects(preparePayload(payload, context, settings, "generation"), /Prompt of 262150 tokens/);
assert.equal(nearLimitCalls, 2);
console.log("request-policy assertions passed");
globalThis.fetch = originalFetch;

// Invoke the registered callback with Pi's real compactor and provider SDK.
// Preparation and provider responses are constructed; no model is contacted.
if (process.env.ALPHAHEBE_TEST_PI_SDK) {
  const requests = [];
  const server = createServer(async (req, res) => {
    let input = "";
    for await (const chunk of req) input += chunk;
    if (req.url === "/tokenize") {
      res.writeHead(200, {"Content-Type": "application/json"});
      res.end(JSON.stringify({count: 123, max_model_len: 262144}));
      return;
    }
    requests.push(JSON.parse(input));
    res.writeHead(200, {"Content-Type": "text/event-stream"});
    for (const choice of [
      {delta: {role: "assistant", content: "Public history summary."}, finish_reason: null},
      {delta: {}, finish_reason: "stop"},
    ]) res.write("data: " + JSON.stringify({id: "fixture", object: "chat.completion.chunk",
      model: "fixture", choices: [{index: 0, ...choice}],
      usage: {prompt_tokens: 123, completion_tokens: 5, total_tokens: 128}}) + "\n\n");
    res.end("data: [DONE]\n\n");
  });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  try {
    const model = {id: "fixture", name: "fixture", provider: "fixture", api: "openai-completions",
      baseUrl: `http://127.0.0.1:${server.address().port}/v1`, contextWindow: 262144,
      maxTokens: 262144, reasoning: true, input: ["text"],
      thinkingLevelMap: {xhigh: "xhigh"},
      cost: {input: 0, output: 0, cacheRead: 0, cacheWrite: 0}};
    const handlers = new Map();
    const policy = {...settings, transient_retries: 3,
      compaction: {enabled: true, reserve_tokens: 32144, keep_recent_tokens: 20000}};
    await runtimeExtension({on: (name, fn) => handlers.set(name, fn)}, policy,
      process.env.ALPHAHEBE_TEST_PI_SDK);
    let aborted = false;
    const cancelled = await handlers.get("before_provider_request")({payload}, {
      signal: AbortSignal.abort(), model, abort: () => { aborted = true; },
    });
    assert.equal(cancelled, undefined);
    assert.equal(aborted, false);
    assert.equal(requests.length, 0);
    const result = await handlers.get("session_before_compact")({
      preparation: {firstKeptEntryId: "fixture-kept", messagesToSummarize: [
        {role: "user", content: "Public conversation fixture.", timestamp: 0}],
        turnPrefixMessages: [], isSplitTurn: false, tokensBefore: 240000,
        fileOps: {read: new Set(), written: new Set(), edited: new Set()},
        settings: {enabled: true, reserveTokens: 32144, keepRecentTokens: 20000}},
      signal: new AbortController().signal,
    }, {model, modelRegistry: {getApiKeyAndHeaders: async () =>
      ({ok: true, apiKey: "fixture", headers: {}, env: {}})}, abort: () => {aborted = true;}});
    assert.equal(aborted, false);
    assert.match(result.compaction.summary, /Public history summary/);
    assert.equal(result.compaction.usage.output, 5);
    assert.equal(requests.length, 1);
    assert.equal(requests[0].seed, 7);
    assert.equal(requests[0].temperature, 0);
    assert.equal(requests[0].top_p, 1);
    assert.equal(requests[0].chat_template_kwargs.reasoning_effort, "xhigh");
    assert.ok(requests[0].messages.every(m => !String(m.content).includes("[Diana token budget]")));
    const cap = requests[0].max_tokens ?? requests[0].max_completion_tokens;
    // Pi sizes the summary from the model's output limit; the policy caps it at
    // the remaining context, as for generation.
    assert.ok(cap > 0 && cap <= 262144 - 123);
    console.log("native compaction assertions passed");
  } finally { server.closeAllConnections(); await new Promise(resolve => server.close(resolve)); }
}
