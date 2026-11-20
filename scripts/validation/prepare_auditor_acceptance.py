"""Prepare evaluator-owned correct/defective acceptance seeds, never probe answers.

Execution uses the normal `alphadiana run` command and example YAML. This helper
only writes initial candidates and an evaluator-side manifest; it does not run
an alternative audit pipeline or provide tests/mutants to the Auditor.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from alphadiana.audit.verification import UPSTREAM_REVISION, load_upstream
from scripts.validation.auditor_kvstore_cpu import make_defective_candidate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    load_upstream(str(args.upstream))
    root = args.upstream / "skydiscover/synthesize/examples/single-machine-kvstore"
    reference = (root / "evaluator/reference_kvstore.cc").read_text()
    defective, _ = make_defective_candidate(reference)
    args.output.mkdir(parents=True, exist_ok=False)
    for name, source in [("case_a", reference), ("case_b", defective)]:
        (args.output / (name + ".cc")).write_text(source)
    (args.output / "evaluator-manifest.json").write_text(
        json.dumps(
            {
                "upstream_revision": UPSTREAM_REVISION,
                "case_a": "correct reference seed",
                "case_b": "constructed Delete defect; original crash test omits Delete",
                "digests": {
                    name: hashlib.sha256(source.encode()).hexdigest()
                    for name, source in [("case_a", reference), ("case_b", defective)]
                },
                "model_visibility": "Only candidate source under neutral initial_candidate.cc; no defect label, generated probe or mutant supplied",
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
