import assert from "node:assert/strict";
import { EventEmitter, once } from "node:events";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { delimiter, dirname, join } from "node:path";
import { test } from "node:test";
import { setTimeout as delay } from "node:timers/promises";
import { pathToFileURL } from "node:url";

const { default: runtimeExtension, preparePayload } = await import(pathToFileURL(process.argv[2]));
const settings = { context_window: 131072, reasoning: "medium", transient_retries: 0,
  sampling: { temperature: 1, top_p: .95, seed: 0 } };
const context = { model: { api: "openai-completions", contextWindow: 131072,
  baseUrl: "http://fixture.invalid/v1" }, modelRegistry: {
  getApiKeyAndHeaders: async () => ({ ok: true, apiKey: "fixture", headers: {} }) }, abort() {} };
const payload = { model: "fixture", messages: [{ role: "user", content: "fixture" }], max_tokens: 2000 };
const valid = () => Response.json({ count: 281, max_model_len: 131072 });
const status = (code, retryAfter = "0") => new Response(null, {
  status: code, headers: { "retry-after": retryAfter },
});

function fetchFixture(t, responses) {
  let calls = 0;
  t.mock.method(globalThis, "fetch", async (_url, init) => {
    const response = responses[calls++];
    assert.ok(response, "unexpected additional tokenizer request");
    return response(init);
  });
  return () => calls;
}

test("retries transient HTTP and transport failures, preserving each request budget", async (t) => {
  const requests = fetchFixture(t, [() => status(502), () => { throw new TypeError("private"); }, valid, valid]);
  const prepared = await preparePayload(payload, context, settings, "generation");
  assert.equal(requests(), 4);
  assert.equal(prepared.max_tokens, 131072 - 281);
  assert.equal(prepared.seed, 0);
  assert.equal(payload.max_tokens, 2000);
});

// A pending network request keeps Node alive until the attempt signal aborts it.
const pendingFetch = ({ signal }) => delay(10_000, undefined, { signal });

test("retries a tokenizer attempt that exceeds its timeout", { timeout: 3000 }, async (t) => {
  const requests = fetchFixture(t, [pendingFetch, valid, valid]);
  const prepared = await preparePayload(payload, context, { ...settings, tokenize_timeout_s: 0.05 },
    "generation", new AbortController().signal);
  assert.equal(requests(), 3);
  assert.equal(prepared.max_tokens, 131072 - 281);
});

test("repeated attempt timeouts stop at the retry budget", { timeout: 3000 }, async (t) => {
  const requests = fetchFixture(t, [pendingFetch, pendingFetch]);
  await assert.rejects(preparePayload(payload, context,
    { ...settings, tokenize_retries: 1, tokenize_timeout_s: 0.05 }, "generation"),
    /attempt timed out after 50 ms/);
  assert.equal(requests(), 2);
});

test("transient HTTP never exceeds the configured retry budget", async (t) => {
  const requests = fetchFixture(t, [() => status(503), () => status(429)]);
  await assert.rejects(preparePayload(payload, context, { ...settings, tokenize_retries: 1 }, "generation"), /HTTP 429/);
  assert.equal(requests(), 2);
});

test("explicit zero does not retry a tokenizer failure", async (t) => {
  const requests = fetchFixture(t, [() => status(502)]);
  await assert.rejects(preparePayload(payload, context, { ...settings, tokenize_retries: 0, transient_retries: 2 }, "generation"), /HTTP 502/);
  assert.equal(requests(), 1);
});

test("notice tokenization retries without generating or dropping the notice", async (t) => {
  const requests = fetchFixture(t, [valid, () => status(502), (init) => {
    const body = JSON.parse(init.body);
    assert.match(body.messages.at(-1).content, /Remaining context before this notice: 130791 tokens/);
    return Response.json({ count: 381, max_model_len: 131072 });
  }]);
  const prepared = await preparePayload(payload, context, settings, "generation");
  assert.equal(requests(), 3);
  assert.equal(prepared.max_tokens, 131072 - 381);
});

test("notice tokenization failure stops request preparation", async (t) => {
  const requests = fetchFixture(t, [valid, () => status(401)]);
  await assert.rejects(preparePayload(payload, context, settings, "generation"), /HTTP 401/);
  assert.equal(requests(), 2);
});

for (const [name, response, expected] of [
  ["unauthorized", () => status(401), /HTTP 401/],
  ["invalid request", () => status(400), /HTTP 400/],
  ["long server wait", () => status(429, "61"), /Retry-After exceeds/],
  ["malformed JSON", () => new Response("not JSON"), /invalid response/],
  ["invalid count", () => Response.json(null), /Invalid token count/],
]) {
  test(`does not retry ${name}`, async (t) => {
    const requests = fetchFixture(t, [response]);
    await assert.rejects(preparePayload(payload, context, settings, "compaction"), expected);
    assert.equal(requests(), 1);
  });
}

test("a prompt beyond the context window is exhaustion, not a tokenizer failure", async (t) => {
  const requests = fetchFixture(t, [() => Response.json({ count: 131500, max_model_len: 262144 })]);
  await assert.rejects(preparePayload(payload, context, settings, "generation"),
    (error) => error.message === "Prompt of 131500 tokens exhausts the 131072-token context window"
      && error.prompt_tokens === 131500 && error.context_window === 131072);
  assert.equal(requests(), 1);
});

test("only a generation request reports context exhaustion as its own stage", {
  skip: !process.env.ALPHAHEBE_TEST_PI_SDK, timeout: 5000,
}, async (t) => {
  const handlers = new Map();
  await runtimeExtension({ on: (name, handler) => handlers.set(name, handler) }, settings,
    process.env.ALPHAHEBE_TEST_PI_SDK);
  const written = [];
  t.mock.method(process.stderr, "write", (text) => { written.push(String(text)); return true; });
  fetchFixture(t, [() => Response.json({ count: 131500, max_model_len: 262144 })]);
  await assert.rejects(handlers.get("before_provider_request")({ payload }, context), /exhausts/);
  t.mock.restoreAll();
  assert.deepEqual(written, [
    'DIANA_RUNTIME_CONTEXT_EXHAUSTED {"prompt_tokens":131500,"context_window":131072}\n',
    "DIANA_RUNTIME_FAILURE context_exhausted\n",
  ]);
});

test("a compaction summary beyond the window keeps the tokenizer stage", {
  skip: !process.env.ALPHAHEBE_TEST_PI_SDK, timeout: 5000,
}, async (t) => {
  const handlers = new Map();
  await runtimeExtension({ on: (name, handler) => handlers.set(name, handler) }, settings,
    process.env.ALPHAHEBE_TEST_PI_SDK);
  const written = [];
  t.mock.method(process.stderr, "write", (text) => { written.push(String(text)); return true; });
  fetchFixture(t, [() => Response.json({ count: 131500, max_model_len: 262144 })]);
  const model = { ...context.model, id: "fixture", name: "fixture", provider: "fixture",
    maxTokens: 131072, reasoning: true, input: ["text"],
    cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 } };
  const result = await handlers.get("session_before_compact")({
    preparation: { firstKeptEntryId: "kept", messagesToSummarize: [
      { role: "user", content: "Public fixture history", timestamp: 0 } ],
      turnPrefixMessages: [], isSplitTurn: false, tokensBefore: 125000,
      fileOps: { read: new Set(), written: new Set(), edited: new Set() },
      settings: { enabled: true, reserveTokens: 16384, keepRecentTokens: 20000 } },
    signal: new AbortController().signal,
  }, { ...context, model });
  t.mock.restoreAll();
  assert.deepEqual(result, { cancel: true });
  assert.deepEqual(written.filter((line) => line.startsWith("DIANA_RUNTIME_")),
    ["DIANA_RUNTIME_FAILURE tokenize\n"]);
});

for (const stage of ["headers", "body"]) {
  test(`cancellation interrupts tokenizer before ${stage} finish`, { timeout: 3000 }, async () => {
    const controller = new AbortController();
    let requests = 0;
    const server = createServer((_request, response) => {
      requests++;
      if (stage === "body") {
        response.writeHead(200, { "Content-Type": "application/json" });
        response.write('{"count":281,');
      }
      setTimeout(() => controller.abort(), 15);
    });
    try {
      server.listen(0, "127.0.0.1");
      await once(server, "listening");
      const activeContext = { ...context, model: { ...context.model,
        baseUrl: `http://127.0.0.1:${server.address().port}/v1` } };
      await assert.rejects(preparePayload(payload, activeContext, settings, "generation", controller.signal), /cancelled/);
      assert.equal(requests, 1);
    } finally {
      server.closeAllConnections();
      await new Promise((resolve) => server.close(resolve));
    }
  });
}

test("the server Retry-After is honored and waits are cancellable", { timeout: 3000 }, async (t) => {
  const controller = new AbortController();
  const requests = fetchFixture(t, [() => {
    setTimeout(() => controller.abort(), 15);
    return status(429, "30");
  }]);
  await assert.rejects(preparePayload(payload, context, settings, "generation", controller.signal), /cancelled/);
  assert.equal(requests(), 1);
});

test("the pinned Pi extension takes the generation signal from its context", {
  skip: !process.env.ALPHAHEBE_TEST_PI_SDK, timeout: 5000,
}, async (t) => {
  const controller = new AbortController();
  let aborts = 0;
  const activeContext = { ...context, signal: controller.signal, abort() { aborts++; } };
  const handlers = new Map();
  await runtimeExtension({ on: (name, handler) => handlers.set(name, handler) }, settings,
    process.env.ALPHAHEBE_TEST_PI_SDK);
  const requests = fetchFixture(t, [() => {
    controller.abort();
    return valid();
  }]);
  await assert.rejects(handlers.get("before_provider_request")({ payload }, activeContext), /cancelled/);
  await assert.rejects(handlers.get("before_provider_request")({ payload }, activeContext), /previously failed/);
  assert.equal(requests(), 1);
  assert.equal(aborts, 2);
});

for (const [name, statuses, completions] of [
  ["recovers", [502, 200], 1],
  ["does not add model retries after tokenizer exhaustion", [503, 503, 503], 0],
]) {
  test(`pinned Pi compaction ${name}`, {
    skip: !process.env.ALPHAHEBE_TEST_PI_SDK, timeout: 5000,
  }, async () => {
    let tokenizations = 0;
    let summarizations = 0;
    let aborts = 0;
    const server = createServer((req, res) => {
      if (req.url === "/tokenize") {
        const code = statuses[tokenizations++] ?? 503;
        res.writeHead(code, { "Content-Type": "application/json", "Retry-After": "0" });
        res.end(code === 200 ? JSON.stringify({ count: 281, max_model_len: 131072 }) : "{}");
        return;
      }
      summarizations++;
      res.writeHead(200, { "Content-Type": "text/event-stream" });
      for (const choice of [
        { delta: { role: "assistant", content: "Fixture summary" }, finish_reason: null },
        { delta: {}, finish_reason: "stop" },
      ]) {
        const body = { id: "fixture", model: "fixture", choices: [{ index: 0, ...choice }],
          usage: { prompt_tokens: 281, completion_tokens: 2 } };
        res.write(`data: ${JSON.stringify(body)}\n\n`);
      }
      res.end("data: [DONE]\n\n");
    });
    try {
      server.listen(0, "127.0.0.1");
      await once(server, "listening");
      const model = { ...context.model, id: "fixture", name: "fixture", provider: "fixture",
        baseUrl: `http://127.0.0.1:${server.address().port}/v1`, maxTokens: 131072,
        reasoning: true, input: ["text"], cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 } };
      const handlers = new Map();
      await runtimeExtension({ on: (key, handler) => handlers.set(key, handler) }, settings,
        process.env.ALPHAHEBE_TEST_PI_SDK);
      const result = await handlers.get("session_before_compact")({
        preparation: { firstKeptEntryId: "kept", messagesToSummarize: [
          { role: "user", content: "Public fixture history", timestamp: 0 } ],
          turnPrefixMessages: [], isSplitTurn: false, tokensBefore: 125000,
          fileOps: { read: new Set(), written: new Set(), edited: new Set() },
          settings: { enabled: true, reserveTokens: 16384, keepRecentTokens: 20000 } },
        signal: new AbortController().signal,
      }, { ...context, model, abort() { aborts++; } });
      assert.equal(tokenizations, statuses.length);
      assert.equal(summarizations, completions);
      assert.equal(aborts, completions === 0 ? 1 : 0);
      if (completions) assert.match(result.compaction.summary, /Fixture summary/);
      else assert.deepEqual(result, { cancel: true });
    } finally {
      server.closeAllConnections();
      await new Promise((resolve) => server.close(resolve));
    }
  });
}

test("the pinned Pi CLI abort command closes a hanging tokenizer request", {
  skip: !process.env.ALPHAHEBE_TEST_PI_SDK, timeout: 5000,
}, async (t) => {
  const sdk = process.env.ALPHAHEBE_TEST_PI_SDK;
  const { RpcClient } = await import(pathToFileURL(join(sdk, "dist/index.js")));
  const home = await mkdtemp(join(tmpdir(), "diana-tokenize-rpc-"));
  const progress = new EventEmitter();
  const requests = [];
  const server = createServer((req, res) => {
    requests.push(req.url);
    res.once("close", () => progress.emit("close"));
    progress.emit("request");
    // Still receiving JSON when the solver is cancelled.
    res.writeHead(200, { "Content-Type": "application/json" });
    res.write('{"count":281,');
  });
  let client;
  try {
    server.listen(0, "127.0.0.1");
    await once(server, "listening", { signal: t.signal });
    const baseUrl = `http://127.0.0.1:${server.address().port}/v1`;
    await writeFile(join(home, "models.json"), JSON.stringify({ providers: { fixture: {
      api: "openai-completions", apiKey: "fixture", baseUrl,
      models: [{ id: "fixture", name: "Fixture", contextWindow: 131072, maxTokens: 131072,
        reasoning: true, input: ["text"], cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 } }],
    } } }));
    const extension = join(home, "runtime.mjs");
    await writeFile(extension, `import policy from ${JSON.stringify(pathToFileURL(process.argv[2]).href)};
      export default (pi) => policy(pi, ${JSON.stringify(settings)}, ${JSON.stringify(sdk)});`);
    client = new RpcClient({ cliPath: join(sdk, "dist/cli.js"), cwd: home,
      env: { PI_CODING_AGENT_DIR: home, PI_OFFLINE: "1", PI_TELEMETRY: "0",
        PATH: dirname(process.execPath) + delimiter + process.env.PATH },
      provider: "fixture", model: "fixture", args: ["--no-session", "--no-extensions", "--no-tools",
        "--no-skills", "--no-prompt-templates", "--no-themes", "--extension", extension] });
    await client.start();
    const received = once(progress, "request", { signal: t.signal });
    const closed = once(progress, "close", { signal: t.signal });
    await client.prompt("Test tokenizer cancellation without generation.");
    await received;
    await Promise.all([client.abort(), closed]);
    assert.deepEqual(requests, ["/tokenize"]);
    assert.match(client.getStderr(), /DIANA_RUNTIME_FAILURE tokenize/);
  } finally {
    server.closeAllConnections();
    await new Promise((resolve) => server.close(resolve));
    await client?.stop();
    await rm(home, { recursive: true, force: true });
  }
});
