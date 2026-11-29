# Podman Runtime Safeguards

AlphaDiana checks the Podman runtime before and during a pilot so configuration
errors are reported early and result evidence stays reviewable. These checks
apply to the opt-in OpenClaw, ZeroClaw, and OpenCode Podman paths documented in
the [Podman runbook](../harnesses/podman-runtime-readiness.md).

## Contributor checks

After changing one of these paths, check the launcher syntax and config matrix
before a real smoke:

```bash
bash -n scripts/validation/run_podman_scale_readiness.sh

export OPENCLAW_GATEWAY_TOKEN="$(python3 -c \
  'import secrets; print(secrets.token_urlsafe(32))')"
bash scripts/validation/run_podman_scale_readiness.sh validate
```

For release evidence, use `gate`, keep its raw logs and audit report, and inspect
the first record in each `results/<run_id>/.../tasks/*.json` sample list. A
runtime-ready row has `score_status: valid_scored`; both `score: 0` and
`score: 1` are valid execution outcomes.
