"""Runtime provenance against constructed packages, checkouts, and task files."""

import hashlib
import json
import re
import shutil
import subprocess
import sys

import numpy as np
import pytest

from alphadiana.harness.direct_vla import provenance

requires_git = pytest.mark.skipif(shutil.which("git") is None, reason="requires git")


@pytest.fixture
def package(tmp_path, monkeypatch):
    """An importable package in a plain directory, outside any Git checkout."""
    root = tmp_path / "packages"
    (root / "provenance_fixture").mkdir(parents=True)
    (root / "provenance_fixture" / "__init__.py").write_text("VALUE = 1\n")
    monkeypatch.syspath_prepend(str(root))
    monkeypatch.delitem(sys.modules, "provenance_fixture", raising=False)
    return root


@pytest.fixture
def checkout(package):
    """The same package committed as a Git checkout; returns its revision."""

    def git(*arguments):
        completed = subprocess.run(
            ["git", "-C", str(package), *arguments],
            check=True,
            capture_output=True,
            text=True,
        )
        return completed.stdout.strip()

    git("init", "-q")
    git("add", ".")
    git(
        "-c",
        "user.name=fixture",
        "-c",
        "user.email=fixture@invalid",
        "commit",
        "-qm",
        "x",
    )
    return git("rev-parse", "HEAD")


@pytest.fixture
def wheel(package):
    """Construct wheel metadata without installing a package or using the network."""
    metadata = package / "provenance_fixture-1.0.dist-info"
    metadata.mkdir()
    (metadata / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: provenance-fixture\nVersion: 1.0\n"
    )
    (metadata / "WHEEL").write_text("Wheel-Version: 1.0\n")
    (metadata / "RECORD").write_text("provenance_fixture/__init__.py,,\n")
    return metadata


def check(monkeypatch, packages, files=None, expected_files=None):
    """Measure and compare against a constructed reference."""
    monkeypatch.setitem(provenance.REFERENCE, "fixture", packages)
    measured = provenance.measure("fixture", files or {})
    return measured, provenance.mismatches("fixture", measured, expected_files or {})


@requires_git
def test_clean_checkout_at_the_pinned_revision_matches(monkeypatch, package, checkout):
    measured, problems = check(
        monkeypatch, {"provenance_fixture": {"revision": checkout}}
    )
    assert problems == []
    found = measured["packages"]["provenance_fixture"]
    assert found["checkout"] == str(package.resolve()) and found["modified"] == []


@requires_git
def test_another_revision_or_a_modified_checkout_is_refused(
    monkeypatch, package, checkout
):
    _, [problem] = check(monkeypatch, {"provenance_fixture": {"revision": "0" * 40}})
    assert f"found {checkout}" in problem
    (package / "provenance_fixture" / "__init__.py").write_text("VALUE = 2\n")
    _, [problem] = check(monkeypatch, {"provenance_fixture": {"revision": checkout}})
    assert "modified tracked files" in problem


def test_revision_pin_refuses_a_package_outside_any_checkout(monkeypatch, package):
    _, [problem] = check(monkeypatch, {"provenance_fixture": {"revision": "0" * 40}})
    assert "found no Git checkout" in problem


def test_wheel_install_is_pinned_by_distribution_version(monkeypatch):
    _, problems = check(monkeypatch, {"numpy": {"version": np.__version__}})
    assert problems == []
    _, [problem] = check(monkeypatch, {"numpy": {"version": "0.0.0"}})
    assert f"expected version 0.0.0, found {np.__version__}" in problem


def test_version_pin_accepts_the_wheel_that_owns_the_import(monkeypatch, wheel):
    # Non-editable wheels built from a local source directory are still supported.
    (wheel / "direct_url.json").write_text(
        json.dumps({"url": "file:///fixture-source", "dir_info": {}})
    )
    measured, problems = check(monkeypatch, {"provenance_fixture": {"version": "1.0"}})
    assert problems == []
    assert measured["packages"]["provenance_fixture"]["wheel_error"] is None


@requires_git
@pytest.mark.parametrize("dirty", [False, True])
def test_version_pin_refuses_editable_source_even_at_the_expected_version(
    monkeypatch, package, wheel, checkout, dirty
):
    (wheel / "direct_url.json").write_text(
        json.dumps({"url": package.as_uri(), "dir_info": {"editable": True}})
    )
    if dirty:
        (package / "provenance_fixture" / "__init__.py").write_text("VALUE = 2\n")
    measured, [problem] = check(monkeypatch, {"provenance_fixture": {"version": "1.0"}})
    assert measured["packages"]["provenance_fixture"]["version"] == "1.0"
    assert "editable installation" in problem
    if dirty:
        assert measured["packages"]["provenance_fixture"]["modified"]


def test_version_pin_refuses_an_import_shadowing_the_installed_wheel(
    monkeypatch, tmp_path, wheel
):
    shadow = tmp_path / "shadow"
    (shadow / "provenance_fixture").mkdir(parents=True)
    (shadow / "provenance_fixture" / "__init__.py").write_text("VALUE = 99\n")
    monkeypatch.syspath_prepend(str(shadow))
    measured, [problem] = check(monkeypatch, {"provenance_fixture": {"version": "1.0"}})
    assert measured["packages"]["provenance_fixture"]["version"] == "1.0"
    assert "import origin is not owned" in problem


@pytest.mark.parametrize("missing", ["WHEEL", "RECORD"])
def test_version_pin_refuses_missing_wheel_evidence(monkeypatch, wheel, missing):
    (wheel / missing).unlink()
    _, [problem] = check(monkeypatch, {"provenance_fixture": {"version": "1.0"}})
    assert "wheel" in problem


@pytest.mark.parametrize("content", ["not-json", "[]", '{"dir_info": null}'])
def test_version_pin_refuses_malformed_installation_metadata(
    monkeypatch, wheel, content
):
    (wheel / "direct_url.json").write_text(content)
    _, [problem] = check(monkeypatch, {"provenance_fixture": {"version": "1.0"}})
    assert "unreadable wheel provenance" in problem


def test_unimportable_package_is_refused(monkeypatch):
    _, [problem] = check(monkeypatch, {"provenance_fixture_absent": {"version": "1"}})
    assert "ModuleNotFoundError" in problem


def test_task_files_must_match_their_reference_digests(monkeypatch, tmp_path):
    path = tmp_path / "task.bddl"
    path.write_text("fixture")
    digest = hashlib.sha256(b"fixture").hexdigest()
    _, problems = check(monkeypatch, {}, {"bddl": path}, {"bddl": digest})
    assert problems == []
    _, [problem] = check(monkeypatch, {}, {"bddl": path}, {"bddl": "0" * 64})
    assert f"expected SHA-256 {'0' * 64}, found {digest}" in problem
    _, [problem] = check(monkeypatch, {}, {"bddl": path})
    assert "has no reference digest" in problem
    _, [problem] = check(monkeypatch, {}, {}, {"bddl": digest})
    assert "not measured" in problem
    _, [problem] = check(monkeypatch, {}, {"bddl": tmp_path / "x"}, {"bddl": digest})
    assert "FileNotFoundError" in problem


def test_reference_pins_each_package_exactly_once():
    assert set(provenance.REFERENCE) == {"liberopro", "robocasa", "robocasa_issue613"}
    for packages in provenance.REFERENCE.values():
        for spec in packages.values():
            [(kind, value)] = spec.items()
            pattern = r"[0-9a-f]{40}" if kind == "revision" else r"\d+(\.\d+)+"
            assert kind in ("revision", "version") and re.fullmatch(pattern, value)


def test_robocasa_legacy_profile_is_explicit_and_keeps_other_runtime_pins(monkeypatch):
    legacy = "921c9a5736a8d0ea5589657898aadcfa55a6a195"
    default = provenance.REFERENCE["robocasa"]
    measured = {
        "packages": {
            name: (
                {
                    "origin": "/fixture",
                    "checkout": "/fixture",
                    "revision": spec["revision"],
                    "modified": [],
                }
                if "revision" in spec
                else {
                    "origin": "/fixture",
                    "version": spec["version"],
                    "wheel_error": None,
                }
            )
            for name, spec in default.items()
        },
        "files": {},
    }
    measured["packages"]["robocasa"]["revision"] = legacy
    assert provenance.mismatches("robocasa", measured, {}, source_revision=legacy) == []
    assert any(
        "expected revision" in e
        for e in provenance.mismatches("robocasa", measured, {})
    )
    measured["packages"]["robosuite"]["modified"] = [" M fixture.py"]
    assert any(
        "modified tracked files" in e
        for e in provenance.mismatches("robocasa", measured, {}, source_revision=legacy)
    )
    for benchmark, revision in [("robocasa", "0" * 40), ("liberopro", legacy)]:
        with pytest.raises(provenance.RuntimeMismatch, match="unsupported explicit"):
            provenance.measure(benchmark, {}, source_revision=revision)
