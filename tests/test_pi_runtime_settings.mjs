// Constructed, network-free request-policy tests (not a model benchmark).
import assert from "node:assert/strict";
import { preparePayload } from "../alphadiana/harness/_native/deploy/pi_runtime.mjs";
const settings = { context_window: 262144, reasoning: "xhigh",
  sampling: {temperature: 0, top_p: 1, seed: 7} };
const context = { model: {api: "openai-completions", contextWindow: 262144,
  baseUrl: "http://fixture.invalid/v1"}, modelRegistry: {
    getApiKeyAndHeaders: async () => ({ok: true, apiKey: "fixture", headers: {}}) } };
const payload = {model: "fixture", messages: [{role: "assistant", content: "prior",
  reasoning_content: "reason"}], max_tokens: 4096};
let count = 100, capacity = 262144, status = 200, body;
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
assert.equal((await preparePayload(payload, context, settings, "compaction")).max_tokens, 4096);
count = 262143;
assert.equal((await preparePayload(payload, context, settings, "compaction")).max_tokens, 1);
count = 262144;
await assert.rejects(preparePayload(payload, context, settings, "generation"));
count = 100; capacity = 131072;
await assert.rejects(preparePayload(payload, context, settings, "generation"));
capacity = 262144; status = 503;
await assert.rejects(preparePayload(payload, context, settings, "generation"), /HTTP 503/);
console.log("request-policy assertions passed");
