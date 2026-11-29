"""Public document validation must follow the frozen archive, not local edits."""

import io
import tarfile

from scripts.validation.check_release_documents import archive_markdown, link_errors


def test_links_use_the_archived_body_and_heading(tmp_path):
    archive_path = tmp_path / "source.tar"
    archived = {
        "README.md": "[Method](docs/method.md#old-heading)\n",
        "docs/method.md": "# New heading\n",
    }
    with tarfile.open(archive_path, "w") as archive:
        for name, text in archived.items():
            payload = text.encode()
            item = tarfile.TarInfo("AlphaDiana/" + name)
            item.size = len(payload)
            archive.addfile(item, io.BytesIO(payload))
    # A later checkout correction cannot repair the already frozen artifact.
    (tmp_path / "README.md").write_text("[Method](docs/method.md#new-heading)\n")
    documents = archive_markdown(archive_path)
    assert link_errors(set(archived), documents) == [
        "README.md: missing anchor: docs/method.md#old-heading"
    ]


def test_public_links_cannot_depend_on_excluded_files():
    documents = {
        "README.md": "[Rules](AGENTS.md)\n[Guide](docs/)\n",
        "docs/README.md": "# Guide\n",
    }
    assert link_errors(set(documents), documents) == [
        "README.md: missing selected target: AGENTS.md"
    ]
