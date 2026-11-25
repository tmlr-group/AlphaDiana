#!/usr/bin/env bash
# Ground truth for the Auditor acceptance cases, outside any audit.
#
# Runs the trusted reference and every prepared case against the pinned
# upstream tests and the evaluator ground-truth tests in the verifier image.
# Expected: the reference and correct_* cases pass everything; each defect_*
# case fails only its ground-truth test (see defects.py) and passes the
# selected crash_durability.cc.
#
#   VERIFIER_IMAGE=sha256:... SKYSYNTH_ROOT=... WORK=/abs/dir \
#     bash scripts/validation/auditor_cases/ground_truth.sh
#
# bounded_memory.cc churns about 2 GB; append-only spill stores, including the
# trusted reference, need more than Diana's 512 MB verifier /tmp, so this
# script defaults TMPFS to 4g.
set -euo pipefail
: "${VERIFIER_IMAGE:?}" "${SKYSYNTH_ROOT:?}" "${WORK:?}"
TMPFS="${TMPFS:-4g}"
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
EX="$SKYSYNTH_ROOT/skydiscover/synthesize/examples/single-machine-kvstore"
rm -rf "$WORK" && mkdir -p "$WORK/interface" "$WORK/tests" "$WORK/subjects"
cp "$EX/evaluator/kvstore_interface.h" "$WORK/interface/"
cp "$EX"/evaluator/tests/*.cc "$EX/evaluator/tests/test.sh" "$HERE"/gt_*.cc "$WORK/tests/"
cp "$EX/evaluator/reference_kvstore.cc" "$WORK/subjects/reference.cc"
(cd "$ROOT" && python3 -c "
import sys
from scripts.validation.auditor_cases.defects import cases
for case, (source, _, _) in cases().items():
    open(sys.argv[1] + '/' + case + '.cc', 'w').write(source)
" "$WORK/subjects")
chmod -R a+rX "$WORK"
tests="crash_durability delete_recovery bounded_memory value_equiv gt_rmw_concurrent gt_cold_overwrite"
printf "%-26s" subject; for t in $tests; do printf "%-19s" "$t"; done; echo
for path in "$WORK"/subjects/*.cc; do
  s="$(basename "$path" .cc)"
  printf "%-26s" "$s"
  for t in $tests; do
    if podman run --rm --network none --user 1000:1000 --read-only --cap-drop=ALL \
        --security-opt=no-new-privileges --ulimit=cpu=120:120 --ulimit=nproc=128:128 \
        --pids-limit=0 --tmpfs "/tmp:rw,size=$TMPFS,mode=1777" -v "$WORK:/w:ro" \
        -e SKYDISCOVER_IMPL="/w/subjects/$s.cc" -e SKYDISCOVER_INTERFACE=/w/interface \
        --entrypoint /bin/bash "$VERIFIER_IMAGE" -c "bash /w/tests/test.sh $t.cc" \
        >"$WORK/$s.$t.log" 2>&1; then
      printf "%-19s" pass
    else
      printf "%-19s" FAIL
    fi
  done
  echo
done
