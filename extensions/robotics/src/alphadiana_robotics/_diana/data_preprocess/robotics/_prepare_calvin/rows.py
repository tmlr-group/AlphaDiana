"""Canonical chain row construction for official CALVIN LH-MTLC.

One prepared row is one evaluation *chain*: an initial condition plus five
ordered subtasks. That is the unit the official protocol scores, and it differs
from the LIBERO preparer, where a row is one Task and one Initial State.

The chain is private. Upstream ``evaluate_policy.py::rollout`` hands the policy
``val_annotations[subtask][0]`` for the current subtask alone, calls
``model.reset()`` at every subtask boundary, and never reveals what comes next.
``statement`` is model-visible in this repository, so it carries the first
subtask's instruction and nothing else; the remaining four live in the private
``env_payload`` for the backend to publish one at a time.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import quote

from alphadiana.data_preprocess.core import (
    NormalizeContext,
    PreparedExample,
    canonical_json,
    raw_digest,
    sha256_hex,
    task_uid,
)

CALVIN_SOURCE_URI = "https://github.com/mees/calvin"
CALVIN_BENCHMARK = "calvin"
# The evaluation suite is the protocol, not a training corpus. LH-MTLC always
# runs in scene D; the D/ABC/ABCD label describes which environments a policy
# was trained on and therefore belongs to the checkpoint, not to these rows.
CALVIN_SUITE = "calvin_lh_mtlc"
EVAL_SCENE = "D"
DEFAULT_SPLIT = "test"
INSTRUCTION_SOURCE = "new_playtable_validation"

# evaluate_policy.py: NUM_SEQUENCES = 1000, EP_LEN = 360, five subtasks a chain.
OFFICIAL_NUM_SEQUENCES = 1000
OFFICIAL_EP_LEN = 360
CHAIN_LENGTH = 5

# A chain carries exactly one prepared initial condition, so every chain is its
# own single-Initial-State Task and the CALVIN backend accepts no other index.
CHAIN_INITIAL_STATE_INDEX = 0

# SHA-256 over the canonical JSON of the official 1,000 chains, measured against
# calvin@fa03f01. Upstream's enumeration is seeded and worker-count independent,
# so this is a fixed point: if a build ever computes something else, the chains
# changed and every previously reported number is against a different benchmark.
OFFICIAL_CHAIN_DIGEST = "5a04e6817c182e2dbe6f1b6b42735deca0fb85f37d6b1da535b75ae44618e38f"

_INITIAL_CONDITION_KEYS = frozenset(
    {
        "led",
        "lightbulb",
        "slider",
        "drawer",
        "red_block",
        "blue_block",
        "pink_block",
        "grasped",
    }
)


def nonempty_string(value: Any, *, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"CALVIN {field} must be a non-empty string")
    return value.strip()


def nonnegative_integer(value: Any, *, field: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"CALVIN {field} must be a non-negative integer")
    if isinstance(value, int):
        converted = value
    elif isinstance(value, str) and value.strip().isdigit():
        converted = int(value.strip())
    else:
        raise ValueError(f"CALVIN {field} must be a non-negative integer")
    if converted < 0:
        raise ValueError(f"CALVIN {field} must be a non-negative integer")
    return converted


def _compose_identity(parts: Sequence[str]) -> str:
    """Join identity components without allowing delimiter collisions."""

    return ":".join(quote(part, safe="") for part in parts)


def enumeration_digest(rows: Sequence[Mapping[str, Any]]) -> str:
    """Return the order-sensitive digest of a whole enumerated chain list."""

    return sha256_hex(
        canonical_json(
            [
                {
                    "initial_condition": dict(row["initial_condition"]),
                    "subtasks": list(row["subtasks"]),
                }
                for row in rows
            ]
        )
    )


def chain_digest(initial_condition: Mapping[str, Any], subtasks: Sequence[str]) -> str:
    """Return the content digest that binds a record id to one chain.

    ``source_record_id`` is a *public* field, so it must not spell the chain
    out: publishing the five subtask names beside the first instruction would
    leak subtasks 2-5 before subtask 1 has been attempted. A digest still binds
    identity to content, so a reseeded or edited upstream enumeration cannot
    reuse an existing ``task_uid``.
    """

    return sha256_hex(
        canonical_json(
            {
                "initial_condition": dict(initial_condition),
                "subtasks": list(subtasks),
            }
        )
    )[:32]


def chain_task_name(chain_index: int) -> str:
    """Return the evaluator-facing Task name for one chain.

    Planning builds its Task uid as ``suite:task_index:task_name`` and a run
    config selects Tasks by that string, so the name must be stable and carry
    no delimiter or whitespace. It stays opaque for the same reason
    ``source_record_id`` is a digest: the uid is written into run configs,
    manifests, metrics and reports, and a name spelling the five subtasks out
    would leak the private chain onto every one of those surfaces.
    """

    return f"chain_{nonnegative_integer(chain_index, field='chain_index'):04d}"


def _initial_condition(value: Any, *, chain_index: int) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"CALVIN chain {chain_index} has no symbolic initial condition")
    keys = {str(key) for key in value}
    if keys != _INITIAL_CONDITION_KEYS:
        raise ValueError(
            f"CALVIN chain {chain_index} initial condition declares {sorted(keys)}, "
            f"expected {sorted(_INITIAL_CONDITION_KEYS)}"
        )
    condition: dict[str, Any] = {}
    for key in sorted(keys):
        item = value[key]
        if isinstance(item, bool) or not isinstance(item, (str, int)):
            raise ValueError(
                f"CALVIN chain {chain_index} initial condition {key!r} must be a string or int"
            )
        condition[key] = int(item) if isinstance(item, int) else str(item)
    return condition


def canonical_rows(
    enumeration: Any,
    *,
    num_sequences: int = OFFICIAL_NUM_SEQUENCES,
) -> list[dict[str, Any]]:
    """Generate one input row per official evaluation chain.

    ``num_sequences`` is not a slicing knob. Upstream allocates chains across
    the 192 valid initial conditions with ``np.array_split(range(n), 192)``, so
    ``get_sequences(n)`` for ``n != 1000`` is a different list, not a prefix of
    the official one. Shard by slicing these rows instead.
    """

    count = nonnegative_integer(num_sequences, field="num_sequences")
    if count < 1:
        raise ValueError("CALVIN num_sequences must be positive")

    instructions = enumeration.validation_instructions
    known_tasks = set(enumeration.task_names)
    sequences = enumeration.get_sequences(count)
    if len(sequences) != count:
        raise RuntimeError(
            f"the pinned CALVIN checkout enumerated {len(sequences)} chains, expected {count}"
        )

    rows: list[dict[str, Any]] = []
    for chain_index, entry in enumerate(sequences):
        try:
            initial_state, eval_sequence = entry
        except (TypeError, ValueError) as exc:
            raise RuntimeError(
                f"CALVIN chain {chain_index} is not an (initial condition, sequence) pair"
            ) from exc
        condition = _initial_condition(initial_state, chain_index=chain_index)
        subtasks = [str(name) for name in eval_sequence]
        if len(subtasks) != CHAIN_LENGTH:
            raise RuntimeError(
                f"CALVIN chain {chain_index} holds {len(subtasks)} subtasks, "
                f"expected {CHAIN_LENGTH}"
            )
        unknown = sorted(set(subtasks) - known_tasks)
        if unknown:
            raise RuntimeError(f"CALVIN chain {chain_index} names unknown subtasks {unknown}")
        if len(set(subtasks)) != len(subtasks):
            raise RuntimeError(f"CALVIN chain {chain_index} repeats a subtask")
        rows.append(
            {
                # A chain is identified by its position in the official
                # enumeration and by a digest of its content. The index alone
                # would be silently reused if upstream ever reseeded; the
                # content alone would not pin the order sharding depends on.
                "source_record_id": _compose_identity(
                    [
                        CALVIN_SUITE,
                        str(chain_index),
                        chain_digest(condition, subtasks),
                    ]
                ),
                "suite": CALVIN_SUITE,
                "chain_index": chain_index,
                "initial_condition": condition,
                "subtasks": subtasks,
                "instructions": [instructions[name] for name in subtasks],
                "eval_scene": EVAL_SCENE,
                "ep_len": OFFICIAL_EP_LEN,
                "instruction_source": INSTRUCTION_SOURCE,
            }
        )

    if count == OFFICIAL_NUM_SEQUENCES:
        observed = enumeration_digest(rows)
        if observed != OFFICIAL_CHAIN_DIGEST:
            raise RuntimeError(
                "the pinned CALVIN checkout enumerated a different official chain list: "
                f"expected digest {OFFICIAL_CHAIN_DIGEST}, got {observed}. A build must not "
                "publish chains that no previously reported number was measured against."
            )
    return rows


def require_private_chain(
    *,
    statement: str,
    source_record_id: str,
    subtasks: Sequence[str],
    instructions: Sequence[str],
) -> None:
    """Refuse any public field that reveals more than the current subtask.

    Both checked fields are published: ``statement`` is what the model reads,
    and ``source_record_id`` travels in the public split beside it. The
    published instruction must be the first subtask's, and neither field may
    carry a later subtask's name or instruction. Upstream gives every task a
    distinct validation instruction, so an exact-substring test has no false
    positives.
    """

    first = instructions[0]
    if statement != first:
        raise ValueError(
            "a CALVIN statement must be exactly the first subtask instruction; "
            f"got {statement!r}, expected {first!r}"
        )
    leaked = [later for later in instructions[1:] if later != first and later in statement]
    if leaked:
        raise ValueError(
            f"a CALVIN statement must not reveal later subtasks, but it contains {leaked}"
        )
    exposed = sorted({item for item in (*subtasks, *instructions) if item in source_record_id})
    if exposed:
        raise ValueError(
            "a CALVIN source_record_id is public and must not spell out the chain, "
            f"but it contains {exposed}"
        )


def canonical_normalizer(
    *,
    environment_version: str,
    source_revision: str,
    calvin_env_revision: str,
    dataset_license: str,
    original_content_owner: str,
    original_content_license: str,
):
    """Map rows generated by ``canonical_rows`` into the shared row contract."""

    def normalize(raw: Mapping[str, Any], context: NormalizeContext) -> PreparedExample:
        record_id = nonempty_string(raw.get("source_record_id"), field="source_record_id")
        suite = nonempty_string(raw.get("suite"), field="suite")
        if suite != CALVIN_SUITE:
            raise ValueError(
                f"canonical CALVIN row suite {suite!r} does not match {CALVIN_SUITE!r}"
            )
        chain_index = nonnegative_integer(raw.get("chain_index"), field="chain_index")
        ep_len = nonnegative_integer(raw.get("ep_len"), field="ep_len")
        if ep_len < 1:
            raise ValueError("CALVIN ep_len must be positive")
        eval_scene = nonempty_string(raw.get("eval_scene"), field="eval_scene")
        instruction_source = nonempty_string(
            raw.get("instruction_source"),
            field="instruction_source",
        )
        condition = _initial_condition(raw.get("initial_condition"), chain_index=chain_index)

        subtasks = raw.get("subtasks")
        instructions = raw.get("instructions")
        for name, value in (("subtasks", subtasks), ("instructions", instructions)):
            if not isinstance(value, Sequence) or isinstance(value, str):
                raise ValueError(f"CALVIN {name} must be a sequence")
            if len(value) != CHAIN_LENGTH:
                raise ValueError(f"CALVIN {name} must hold exactly {CHAIN_LENGTH} entries")
        subtasks = [nonempty_string(item, field="subtask") for item in subtasks]
        instructions = [nonempty_string(item, field="instruction") for item in instructions]

        statement = instructions[0]
        require_private_chain(
            statement=statement,
            source_record_id=record_id,
            subtasks=subtasks,
            instructions=instructions,
        )

        return PreparedExample(
            task_uid=task_uid(context.source_id, record_id),
            source_id=context.source_id,
            source_record_id=record_id,
            source_order=context.source_order,
            split=context.split,
            group_id=suite,
            statement=statement,
            domain="robotics",
            answer="environment",
            answer_type="none",
            env_payload={
                "benchmark": CALVIN_BENCHMARK,
                "environment_version": environment_version,
                "source_revision": source_revision,
                "calvin_env_revision": calvin_env_revision,
                "suite": suite,
                # Evaluation planning schedules a Suite of Tasks, each with its
                # own Initial States, and rejects a row that names none. A
                # chain is that unit here, so it is both the Task and its single
                # Initial State. ``chain_index`` stays as well: it is what the
                # backend resolves the chain by.
                "task_index": chain_index,
                "task_name": chain_task_name(chain_index),
                "initial_state_index": CHAIN_INITIAL_STATE_INDEX,
                "chain_index": chain_index,
                "initial_condition": condition,
                "subtasks": subtasks,
                "instructions": instructions,
                "eval_scene": eval_scene,
                "ep_len": ep_len,
                "instruction_source": instruction_source,
            },
            extra={
                "source_instruction_key": "instructions",
                "source_id_key": "source_record_id",
                "source_suite_key": "suite",
                "source_fields": sorted(raw),
                "source_metadata": {
                    "chain_length": CHAIN_LENGTH,
                    "published_subtask_index": 0,
                },
            },
            grader_id="environment_success",
            source_uri=CALVIN_SOURCE_URI,
            source_revision=source_revision,
            dataset_license=dataset_license,
            original_content_owner=original_content_owner,
            original_content_license=original_content_license,
            raw_digest=raw_digest(raw),
            builder_version=context.builder_version,
        )

    return normalize
