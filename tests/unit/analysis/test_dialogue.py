import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")
sm = pytest.importorskip("statsmodels.api")
pytest.importorskip("numba")

from alphadiana.analysis._dialogue_statistics import _hlm_pvalue_per_row  # noqa: E402 - optional dependency guards must run first
from alphadiana.analysis.dialogue import Dialogue  # noqa: E402 - optional dependency guards must run first


def test_hlm_models_score_as_the_response():
    rng = np.random.default_rng(113)
    sample = np.repeat(np.arange(10), 12)
    quality = rng.normal(size=len(sample))
    gene = rng.normal(size=len(sample))
    score = (
        3 * gene + quality + rng.normal(size=10)[sample] + rng.normal(size=len(sample))
    )
    actual = _hlm_pvalue_per_row(
        gene[None, :], score, pd.DataFrame({"quality": quality}), sample
    )
    design = np.column_stack((np.ones(len(sample)), gene, quality))
    reference = sm.MixedLM(score, design, groups=sample).fit(reml=True)
    np.testing.assert_allclose(
        actual["estimate"].iloc[0], reference.params[1], rtol=1e-4
    )
    assert actual["estimate"].iloc[0] > 2
    assert actual["pvalue"].iloc[0] < 1e-12


def test_fit_validates_cell_metadata_before_mutation():
    data = ad.AnnData(
        np.ones((2, 3)),
        obs=pd.DataFrame(
            {"ct": ["B", "T"], "s": ["one", "two"], "cellQ": [1.0, np.nan]},
            index=["a", "b"],
        ),
    )
    dialogue = Dialogue(celltype_key="ct", sample_key="s")
    with pytest.raises(ValueError, match="complete observations"):
        dialogue.fit_programs(data)
    assert "dialogue" not in data.uns
    assert "X_dialogue_cca" not in data.obsm


def test_program_stages_resume_after_h5ad_with_special_labels(tmp_path):
    pytest.importorskip("scanpy")
    rng = np.random.default_rng(123)
    types = ["A", "A_B", "B_C", "C", "T/NK"]
    sample = np.repeat([f"s{i}" for i in range(6)], 5)
    labels = np.repeat(types, len(sample))
    programs = rng.normal(size=(6, 7)) * 4
    embedding = np.tile(np.repeat(programs, 5, axis=0), (len(types), 1))
    embedding += rng.normal(size=embedding.shape) * 0.1
    obs = pd.DataFrame(
        {
            "ct": labels,
            "s": np.tile(sample, len(types)),
            "cellQ": rng.normal(size=len(labels)),
        },
        index=[f"cell{i}" for i in range(len(labels))],
    )
    pcs = pd.DataFrame(embedding, index=obs.index, columns=[f"PC{i}" for i in range(7)])
    data = ad.AnnData(embedding + 8, obs=obs, obsm={"X_pca": pcs})
    configuration = {
        "celltype_key": "ct",
        "sample_key": "s",
        "n_components": 7,
        "n_programs": 2,
        "n_genes_per_signature": 3,
        "n_permutations": 3,
        "empirical_alpha": 0.99,
        "min_cells_per_sample": 3,
    }
    model = Dialogue(**configuration)
    model.fit_programs(data)
    first = tmp_path / "fit.h5ad"
    data.write_h5ad(first)
    restored = ad.read_h5ad(first)
    model.test_celltype_pairs(data)
    model.test_celltype_pairs(restored)
    second = tmp_path / "pairs.h5ad"
    restored.write_h5ad(second)
    restored = ad.read_h5ad(second)
    assert len(restored.uns["dialogue"]["pair_results"]) == 10

    wrong = Dialogue(**(configuration | {"n_programs": 1}))
    with pytest.raises(ValueError, match="n_programs.*differs"):
        wrong.refine_scores(restored)
    model.refine_scores(data)
    Dialogue(**restored.uns["dialogue"]["params"]).refine_scores(restored)
    assert "T%2FNK" in restored.uns["dialogue"]["gene_pvalues"]
    np.testing.assert_array_equal(data.obsm["X_dialogue"], restored.obsm["X_dialogue"])
    assert model.get_program_genes(
        restored, program="MCP1", celltype="T/NK"
    ) == model.get_program_genes(data, program="MCP1", celltype="T/NK")
