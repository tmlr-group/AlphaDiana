import json
import subprocess
import sys

import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
sparse = pytest.importorskip("scipy.sparse")



@pytest.fixture
def cells():
    labels = ["second", "first", "second", "third"]
    categories = pd.Index(["first", "second", "third"], dtype=object)
    return ad.AnnData(
        np.zeros((4, 1)),
        obs=pd.DataFrame(
            {"perturbation": pd.Categorical(labels, categories=categories)},
            index=pd.Index(["c0", "c1", "c2", "c3"], dtype=object),
        ),
        var=pd.DataFrame(index=pd.Index(["v0"], dtype=object)),
        obsm={"X_pca": np.array([[0], [4], [2], [7]], dtype=np.float32)},
    )


@pytest.mark.parametrize("sparse_input", [False, True])
def test_pairwise_axis_order_and_observed_values(cells, sparse_input):
    from alphadiana.analysis.energy_distance import pairwise_energy_distance

    if sparse_input:
        cells.obsm["X_pca"] = sparse.csr_matrix(cells.obsm["X_pca"])
    frame = pairwise_energy_distance(cells)
    assert frame.index.tolist() == frame.columns.tolist() == ["second", "first", "third"]
    expected_axis = pd.CategoricalIndex(cells.obs["perturbation"].unique(), name="perturbation")
    pd.testing.assert_index_equal(frame.index, expected_axis)
    pd.testing.assert_index_equal(frame.columns, expected_axis)
    assert frame.name == "pairwise edistance"
    np.testing.assert_array_equal(frame, [[0, 5, 11], [5, 0, 6], [11, 6, 0]])

    reordered = pairwise_energy_distance(cells, groups=["third", "second"])
    axis = pd.Index(["third", "second"], name="perturbation")
    pd.testing.assert_frame_equal(reordered, pd.DataFrame([[0.0, 11.0], [11.0, 0.0]], index=axis, columns=axis))
    assert not cells.obsp


@pytest.mark.parametrize(
    ("options", "error", "message"),
    [
        ({"groups": ["absent"]}, ValueError, "absent"),
        ({"groups": ["first", "first"]}, ValueError, "duplicate"),
        ({"groups": []}, ValueError, "at least one"),
        ({"groupby": "absent"}, KeyError, "absent"),
        ({"obsm_key": "absent"}, KeyError, "absent"),
    ],
)
def test_invalid_requests(cells, options, error, message):
    from alphadiana.analysis.energy_distance import pairwise_energy_distance

    with pytest.raises(error, match=message):
        pairwise_energy_distance(cells, **options)


def test_nonfinite_representation(cells):
    from alphadiana.analysis.energy_distance import pairwise_energy_distance

    cells.obsm["X_pca"][0, 0] = np.inf
    with pytest.raises(ValueError, match="non-finite"):
        pairwise_energy_distance(cells)


def test_workflow_python_cli_and_offline_report(cells, tmp_path, monkeypatch):
    from alphadiana.workflows.pertpy_distance import run_energy_distance

    pytest.importorskip("seaborn")
    monkeypatch.setenv("MPLBACKEND", "Agg")
    source = tmp_path / "input.h5ad"
    cells.write_h5ad(source)
    python_dir, cli_dir = tmp_path / "python", tmp_path / "cli"
    artifact = run_energy_distance(source, python_dir)
    cli = [sys.executable, "-m", "alphadiana.workflows.pertpy_distance"]
    result = subprocess.run(
        [*cli, "run", str(source), str(cli_dir)],
        check=True,
        capture_output=True,
        text=True,
    )
    assert result.stdout.strip() == str(cli_dir / "distance.json")
    assert artifact.read_bytes() == (cli_dir / "distance.json").read_bytes()
    data = json.loads(artifact.read_text())
    assert data["groups"] == ["second", "first", "third"]
    assert data["group_categories"] == {"labels": ["first", "second", "third"], "ordered": False}
    assert "<svg" in (cli_dir / "heatmap.svg").read_text()

    source.unlink()
    restored = tmp_path / "restored.svg"
    subprocess.run([*cli, "render", str(artifact), str(restored)], check=True)
    assert "<svg" in restored.read_text()
    with pytest.raises(FileExistsError):
        run_energy_distance(source, python_dir)
