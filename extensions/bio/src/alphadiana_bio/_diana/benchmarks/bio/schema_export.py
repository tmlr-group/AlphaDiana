"""Check or write the Bio evaluation contracts' packaged JSON Schemas."""

import argparse
import json
from importlib.resources import files

from alphadiana.benchmarks.bio.knowledge_graph import SCHEMA_MODELS as KG_SCHEMA_MODELS
from alphadiana.benchmarks.bio.manifest import BioManifest
from alphadiana.benchmarks.bio.score_artifact import SCHEMA_MODELS


def snapshots():
    roots = {
        files("alphadiana.bio").joinpath("json"): {
            **SCHEMA_MODELS,
            **KG_SCHEMA_MODELS,
            "bio_evaluation_manifest": BioManifest,
        }
    }
    return {
        root / (name + ".json"): json.dumps(
            model.model_json_schema(), indent=2, sort_keys=True
        )
        + "\n"
        for root, models in roots.items()
        for name, model in models.items()
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    mismatches = []
    for path, text in snapshots().items():
        if args.write:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        elif not path.is_file() or json.loads(path.read_text()) != json.loads(text):
            mismatches.append(path.name)
    if mismatches:
        parser.error("Missing or stale schemas: " + ", ".join(mismatches))


if __name__ == "__main__":
    main()
