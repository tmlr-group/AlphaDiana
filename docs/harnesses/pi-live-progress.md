# Observe Pi without changing its answer contract

New runs may opt into `agent.config.progress_logging: true` with the Podman
runtime. It is off by default. The image must contain the matching `bridge.py`
and `pi_progress.py`; rebuild/pin that image explicitly before enabling it.
This does not attach logging retroactively to an already running episode.

The bridge projects Pi JSONL events onto stderr as `DIANA_PI_PROGRESS {json}`:

- `turn_start`: a model turn starts; this does not prove generation has begun.
- `thinking`: a reasoning delta, not a final answer.
- `tool_execution_start` / `tool_execution_end`: tool name, call ID and error
  status. Arguments, environment and tool-result bodies are not copied.
- `assistant_text`: visible text, possibly plans or source. It is not yet an
  accepted submission.
- `assistant_end`: stop reason and presence of text/tools.
- `process_exit`: Pi process exit, not successful scoring or promotion.

Each record has a sequence and timestamp. Content previews are bounded to
2,048 characters per record and observations to 8 MiB per episode. Oversized
events are explicitly marked `event_omitted`; the size cap produces
`observation_truncated`. A silent interval therefore does not by itself prove
a stalled model. A separate reserved phase budget keeps tool/assistant-end
markers visible after text previews hit their cap; exhaustion of that budget
explicitly marks all observations truncated. Observations cannot be used as
evaluation or training evidence.

The existing host-only, mode-0600 conmon spool records stderr immediately. It
is not mounted into Pi's filesystem. For a task-owned container find its path:

```sh
podman inspect CONTAINER --format '{{.HostConfig.LogConfig.Path}}'
tail -F /the/returned/native.log
```

Read the `stderr` records prefixed `DIANA_PI_PROGRESS`. Do not publish these
logs unredacted: thinking and answer text may contain task-private information.
They inherit the execution's protected evidence boundary, including during
private evaluation. The spool is temporary and removed by normal episode
cleanup; the completed canonical result retains the original `native_events`
and final source. Save an authorized protected copy if a permanent live-log
timeline is required.

The observer reads an anonymous temporary stdout file with `pread`, which does
not move Pi's writer offset. Standard `communicate` still owns stdin, stderr,
timeouts and subprocess cleanup. Exact canonical stdout is parsed only after
process exit, as before. Malformed/partial output and abnormal exits are not
salvaged into answers. The final JSON packet remains the only stdout protocol;
the protected spool decoder already separates stderr from that packet.

Native host-process runs currently reject this option: their outer transport
buffers stderr, so accepting it would falsely promise live visibility. No
model request, sampling setting, context, turn limit, evaluator or fallback
policy is changed by enabling observations.
