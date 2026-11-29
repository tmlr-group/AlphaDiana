# Native investigation conversations

Prepare an evidence response with checked sources, an exact saved connection and
explicit call/output/deadline limits. Starting it is a separate admission action.
The assistant shares the native execution owner with Studio; benchmark jobs keep
their existing Runner authority.

## Read tools and citations

`assistant.prepare` optionally accepts `tool_operations`. Discovery returns the
allowed `assistant_read_tools`: source observation/inspection, workflow reports,
metrics, comparisons, asset/dashboard history and native index queries/status.
The frozen connection must admit function tools. File/code execution, writes,
notifications and experiment submission are absent from this profile.

The model calls one `workspace_query` function with an admitted operation and
arguments. The canonical operation validates scope, arguments, source references
and public projections. A turn admits at most eight read queries, 64 KiB of total
query evidence and its declared number of physical model calls. Tool requests,
receipts, citations and returned messages persist before another model request.
Each additional generation consumes the turn's call budget. No transport retries
or tool-triggered writes occur.

Tool outputs are untrusted evidence. They cannot expand the tool profile or alter
permissions. Each receipt assigns a stable citation number and response digest.
The final answer validates evidence citations and distinguishes hypotheses. Drafts
stay inert; preview and approval use their canonical owner's ordinary receipt.

## Continue, cancel and reopen

`execution.events` is the canonical append-only transcript, with cursor reads.
`assistant.conversation` derives model messages from that log and dispatches no
work. The GUI can reopen the transcript independently of response rendering.
Physical replies and usage persist before citation projection, so a projection
failure leaves inspectable paid history.

`assistant.continue` requires a terminal completed, invalid-output or cancelled
turn, its current `event_cursor`, a new question and explicit new limits. It
prepares the next turn under the same execution ID. **Run admitted response**
starts it separately. Repeated preparation receipts do not add another turn.
Earlier request IDs, usage, source citations and action previews remain retained.

Cancellation during a tool read retains the returned receipt and stops the next
generation. A cancelled incomplete tool protocol remains in the raw log; the next
explicit turn uses the complete message prefix. Restart after an uncertain
dispatch requires reconciliation. Reopening or closing the drawer never replays
a model request. A fresh server credential check before every read/next request
enforces revocation, expiry, role changes and workspace-root binding.

The native conversation profile uses the configured Core generation backend.
Optional Halo deployment and isolated file/code tools require their own qualified
profiles. An unavailable provider leaves ordinary native inspection usable.
