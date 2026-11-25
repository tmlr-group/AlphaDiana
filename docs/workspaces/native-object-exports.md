# Native object exports

The native workspace can publish its public, fixed-source export pages to an
explicit server-owned immutable HTTP destination. Administrators can also save
interval schedules. Both use `ExportJobs` source watermarks and the ordinary
workspace permission and receipt authority. Installing Diana starts no poller or
storage service.

## Start the optional local receiver

The matching Core GUI distribution includes a CPU-only receiver. Configure a
dedicated `DIANA_OBJECT_WRITE_KEY` in its process environment, then run:

```bash
python -m alphacore_gui.objectstore --directory ./object-archive --doctor
python -m alphacore_gui.objectstore --directory ./object-archive --port 9001
```

The receiver listens on loopback. It stores bytes in Core's content-addressed
`ArtifactStore` and commits object keys in a private SQLite index. Restart retains
keys and digests. Credential rotation takes effect on the next request. Importing
the module starts no service. `/health` reports the profile and index health;
authorized GET reopens an object. There is no automatic object deletion.

Configure the dashboard's `--object-targets destinations.json`:

```json
{
  "archive": {
    "url": "http://127.0.0.1:9001/objects",
    "credential_ref": "DIANA_OBJECT_WRITE_KEY"
  }
}
```

The dashboard process resolves this dedicated credential on the server. The
browser, CLI and MCP see destination identifiers and capabilities. Provider
grants do not grant object-storage access. In multi-user mode extend the existing
`--workspace-policy` file:

```json
{
  "providers": {},
  "callouts": {},
  "objects": {"research": ["archive"]}
}
```

Omitting `objects` preserves existing policies and grants no object destinations
to authenticated workspaces. The explicit local operator can use configured
destinations. The profile is `http-immutable-v1`; S3 signing, IAM-role access,
external media and licensed upstream controls are separate capabilities.

## Publish and reopen

In Workspace → Export and recovery, select source runs and complete a durable
public export. Choose a destination and prepare its publication. Each explicit
step verifies or uploads one page. The final step publishes a manifest containing
page keys, SHA256 values, sizes, source watermarks and completeness. The UI can
reopen retained publications, cancel them and explicitly resume them.

Equivalent canonical operations are:

1. `export.prepare`, `export.start`, `export.get` materialize the public snapshot.
2. `export.publish_prepare` freezes the export revision and destination identity.
3. `export.publish_step` advances one object. Supply `expected_version` from the
   current publication and a request ID. Replaying that request retains its exact
   object and response; a fresh revision admits the next object.
4. `export.publish_get` reopens state. `export.publish_cancel` stops future steps;
   a later step requires explicit `resume=true`.

Uploading requires `manage`. Reads retain the existing `read` scope. Workspace
grants apply before the destination can be selected. Changing a configured URL or
credential reference invalidates a prepared publication; rotating the credential
value retains its identity. Redirects and environment proxies are disabled.

## Schedule windows

`export.schedule_save` saves selected runs, page size, destination, enabled state
and an interval of 60–86400 seconds. The saved definition has a version. The UI
can create, enable/disable and cancel active windows. The same API supports
editing inputs after finishing or cancelling the active window.

`export.schedule_tick` advances up to four schedules by default, with a rotating
cursor. Each schedule materializes one fixed-source export, then advances one
object per poll. One active window finishes before a new current UTC window
starts. Offline historical windows are counted as skipped; they are not claimed
as completed exports or implicitly backfilled. Source changes during paging fail
that export. A new window takes a new snapshot.

Polling is disabled by default. Enable it explicitly with
`--export-interval 30`. In multi-user mode, configure a service key with `read`
and `manage` through `--export-token-ref DIANA_EXPORT_TOKEN`. The native service
resolves and authenticates it before each batch. Revoking the key stops future
batches and preserves historical attribution. The poller uses the default
workspace only; other workspaces can advance their own schedules through the
scoped API. No model call or notification is part of export scheduling.

## Storage and recovery contract

The receiver profile requires HEAD and conditional PUT. HEAD returns stored
`X-Diana-SHA256` and `Content-Length`. PUT requires `If-None-Match: *` and the
expected SHA256. Existing keys are immutable. After any acknowledged PUT the
client verifies HEAD; transport acknowledgement alone does not complete a page.
A lost reply leaves an explicit unknown state. A subsequent step first checks
the same key/digest, so a committed object is reused without another PUT.

Exports retain the existing 64 MiB/100000-observation source bound and each
uploaded JSON object is at most 16 MiB. Oversized pages fail explicitly. Published
completeness means the selected source snapshot, with a manifest stating that
changed or late source bytes require a new export. It does not claim one
transaction across Diana and an external analytics mirror.

Native private backups include exactly the export pages committed at the
coordinated database cut, plus publication/schedule cursors and receipts. Restore
starts no poller and dispatches no work. Reopening keeps the same page hashes and
continues the existing publication. The separately configured object archive has
its own index/blob backup boundary.

Deletion preview identifies active export jobs, publications and enabled
schedules. Cancel or disable these dependencies before applying retention. Each
upload step shares the existing run leases and checks native tombstones; deleting
a source prevents later republishing from an old prepared export. Ordinary
source-file expiry and an explicit deletion tombstone remain distinct states.

This extends #177. Optional external-engine deployment, its coordinated upgrade
and recovery acceptance, and the complete canonical issue remain open.
