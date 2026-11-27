"""Audit document selection against real source, sdist and wheel artifacts."""

import argparse
import csv
import json
import posixpath
import re
import subprocess
import tarfile
import unicodedata
import zipfile
from pathlib import Path
from urllib.parse import unquote

INTERNAL = (".agents/", ".claude/", ".github/", "docs/validation/")
INTERNAL_FILES = {"AGENTS.md", "CLAUDE.md", "SKILLS.md"}
RUNTIME = ("alphadiana/harness/skills/", "alphadiana/services/research/skills/")
PROMPT = "alphadiana/analysis/actions/action_prompt.md"


def internal(path):
    return path in INTERNAL_FILES or path.startswith(INTERNAL)


def archive_files(path, strip_root=False):
    if path.suffix == ".whl":
        with zipfile.ZipFile(path) as archive:
            names = [name for name in archive.namelist() if not name.endswith("/")]
    else:
        with tarfile.open(path) as archive:
            names = [
                item.name.removeprefix("./")
                for item in archive
                if item.isfile() or item.issym()
            ]
    if strip_root:
        names = [name.split("/", 1)[1] for name in names if "/" in name]
    return set(names)


def document(path):
    name = Path(path).name.lower()
    return (
        Path(path).suffix.lower() in {".md", ".rst", ".txt"}
        or name.startswith(("license", "notice", "third_party_notices"))
        or path.startswith("docs/validation/")
        and path.endswith(".json")
    )


def slug(text):
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"!?\[([^]]+)\]\([^)]*\)", r"\1", text)
    text = "".join(
        char
        for char in text.lower()
        if char in " -_" or unicodedata.category(char)[0] in "LN"
    )
    return text.replace(" ", "-")


def anchors(text):
    found = set(re.findall(r'(?:id|name)=["\x27]([^"\x27]+)', text))
    counts = {}
    for heading in re.findall(
        r"^#{1,6}\s+(.+?)\s*#*$", without_code(text), re.MULTILINE
    ):
        base = slug(heading)
        count = counts.get(base, 0)
        counts[base] = count + 1
        found.add(f"{base}-{count}" if count else base)
    return found


def without_code(text):
    return re.sub(
        r"^\s*(`{3,}|~{3,}).*?^\s*\1\s*$", "", text, flags=re.MULTILINE | re.DOTALL
    )


def archive_markdown(path):
    with tarfile.open(path) as archive:
        return {
            item.name.removeprefix("./").split("/", 1)[1]: archive.extractfile(item)
            .read()
            .decode("utf-8")
            for item in archive
            if item.isfile() and item.name.endswith(".md") and "/" in item.name
        }


def link_errors(selected, documents):
    errors = []
    for name, content in sorted(documents.items()):
        # Upstream skill references retain their original structure and semantics.
        if name.startswith(RUNTIME):
            continue
        text = without_code(content)
        links = re.findall(r'!?\[[^\]]*\]\(<?([^\s)>]+)>?(?:\s+"[^"]*")?\)', text)
        links += re.findall(r'(?:href|src)=["\x27]([^"\x27]+)', text)
        links += re.findall(r"^\[[^]]+\]:\s*<?([^\s>]+)", text, re.MULTILINE)
        for url in links:
            if re.match(r"(?:[a-z][a-z0-9+.-]*:|//)", url, re.IGNORECASE):
                continue
            path, _, anchor = unquote(url).partition("#")
            target = (
                posixpath.normpath(posixpath.join(posixpath.dirname(name), path))
                if path
                else name
            )
            if target.startswith(("../", "/")) or target == "..":
                errors.append(f"{name}: outside source: {url}")
                continue
            if target not in selected and f"{target}/README.md" in selected:
                target += "/README.md"
            if target not in selected:
                errors.append(f"{name}: missing selected target: {url}")
            elif (
                anchor
                and target.endswith(".md")
                and anchor not in anchors(documents[target])
            ):
                errors.append(f"{name}: missing anchor: {url}")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        required=True,
        help="git archive tar with a single root prefix",
    )
    parser.add_argument("--sdist", type=Path, required=True)
    parser.add_argument("--wheel", type=Path, action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    tracked = (
        subprocess.check_output(["git", "ls-files", "-z"], cwd=root)
        .decode()
        .split("\0")
    )
    tracked = {name for name in tracked if name}
    sets = {
        "source": archive_files(args.source, True),
        "sdist": archive_files(args.sdist, True),
    }
    wheels = {path.name: archive_files(path) for path in args.wheel}
    wheel_files = set().union(*wheels.values())
    errors = []
    for kind, files in sets.items():
        errors += [
            f"{kind}: internal document included: {name}"
            for name in sorted(files)
            if internal(name)
        ]
    errors += [
        f"wheel: internal document included: {name}"
        for name in sorted(wheel_files)
        if internal(name)
    ]
    for name in tracked:
        wheel_name = re.sub(r"^extensions/(?:bio|robotics)/src/", "", name)
        package_notice = name.startswith(("alphadiana/", "extensions/")) and (
            Path(name)
            .name.lower()
            .startswith(("license", "notice", "third_party_notices"))
            or name.endswith("/UPSTREAM.md")
            or "/third_party/" in name
            and name.endswith(".txt")
        )
        if name == PROMPT or name.startswith(RUNTIME) or package_notice:
            for kind, files in sets.items():
                if name not in files:
                    errors.append(f"{kind}: resource/notice missing: {name}")
            if (
                name.startswith("alphadiana/") or "/src/" in name
            ) and wheel_name not in wheel_files:
                errors.append(f"wheel: resource/notice missing: {name}")
    for wheel, files in wheels.items():
        for notice in ("LICENSE", "NOTICE.txt"):
            if not any(
                name.endswith(f".dist-info/licenses/{notice}") for name in files
            ):
                errors.append(f"{wheel}: distribution notice missing: {notice}")
    errors += link_errors(sets["source"], archive_markdown(args.source))
    args.output.mkdir(parents=True, exist_ok=True)
    for kind, files in {**sets, **wheels}.items():
        (args.output / f"{kind}-files.txt").write_text("\n".join(sorted(files)) + "\n")
    rows = []
    for name in sorted(filter(document, tracked)):
        path = Path(name)
        owner = next(
            (
                str(parent / "README.md")
                for parent in (path.parent, *path.parents)
                if str(parent / "README.md") in tracked
            ),
            "README.md",
        )
        wheel_name = re.sub(r"^extensions/(?:bio|robotics)/src/", "", name)
        role = (
            "development/history"
            if internal(name)
            else "runtime input"
            if name == PROMPT or name.startswith(RUNTIME)
            else "license/provenance"
            if path.name.lower().startswith(
                ("license", "notice", "third_party", "upstream")
            )
            else "public guide/source reference"
        )
        rows.append(
            {
                "path": name,
                "role": role,
                "owner_index": owner,
                "public_source": name in sets["source"],
                "documentation_navigation": "excluded"
                if internal(name)
                else "runtime/reference"
                if role == "runtime input"
                else "guide/index"
                if name.startswith(("docs/", "extensions/")) or name == "README.md"
                else "source reference",
                "sdist": name in sets["sdist"],
                "wheel": wheel_name in wheel_files,
                "dev_retention": name,
            }
        )
    with (args.output / "documents.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "documents": len(rows),
        "artifact_files": {
            key: len(value) for key, value in {**sets, **wheels}.items()
        },
        "errors": sorted(errors),
        "unchecked": [
            "external URLs",
            "upstream runtime skill hyperlinks",
            "live model/container/GPU behavior",
        ],
    }
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
