import numpy as np
import pandas as pd
import pytest
from scipy.sparse import csr_matrix, issparse

ad = pytest.importorskip("anndata")
pytest.importorskip("scanpy")
pytest.importorskip("fast_array_utils")
pytest.importorskip("numba")

from alphadiana.analysis.mixscale import Mixscale  # noqa: E402 - optional dependency guards must run first
from alphadiana.analysis.mixscape import Mixscape  # noqa: E402 - optional dependency guards must run first


@pytest.mark.parametrize("as_sparse", [False, True])
def test_replicate_signature_respects_interleaved_rows_and_copy(as_sparse):
    values = np.array([[3.0, 1.0], [6.0, 2.0], [2.0, 1.0], [5.0, 5.0], [6.0, 3.0]])
    labels = pd.DataFrame(
        {
            "label": ["control", "test", "test", "control", "control"],
            "batch": ["a", "b", "a", "b", "b"],
        },
        index=[f"obs{i}" for i in range(len(values))],
    )
    data = ad.AnnData(csr_matrix(values) if as_sparse else values, obs=labels)
    observed = Mixscape().perturbation_signature(
        data,
        "label",
        "control",
        ref_selection_mode="split_by",
        split_by="batch",
        copy=True,
    )
    assert "X_pert" not in data.layers
    signatures = observed.layers["X_pert"]
    assert issparse(signatures) == as_sparse
    np.testing.assert_array_equal(
        signatures.toarray() if as_sparse else signatures,
        [[0, 0], [-0.5, 2], [1, 0], [0.5, -1], [-0.5, 1]],
    )


def test_signature_reports_split_without_controls_before_writing_result():
    data = ad.AnnData(
        np.ones((2, 2)),
        obs=pd.DataFrame(
            {"label": ["control", "sample"], "batch": ["a", "b"]}, index=["a", "b"]
        ),
    )
    with pytest.raises(ValueError, match="Each split"):
        Mixscale().perturbation_signature(
            data, "label", "control", ref_selection_mode="split_by", split_by="batch"
        )
    assert "X_pert" not in data.layers


@pytest.mark.parametrize("as_sparse", [False, True])
def test_signature_keeps_fractional_values_and_retains_unlabeled_cells(as_sparse):
    values = np.arange(3).reshape(-1, 1)
    data = ad.AnnData(
        csr_matrix(values) if as_sparse else values,
        obs=pd.DataFrame(
            {"label": ["NT", "NT", None], "split": [1, 1, 1]}, index=["a", "b", "c"]
        ),
    )
    Mixscape().perturbation_signature(
        data, "label", "NT", ref_selection_mode="split_by", split_by="split"
    )
    signature = data.layers["X_pert"]
    np.testing.assert_array_equal(
        signature.toarray() if as_sparse else signature, [[0.5], [-0.5], [-1.5]]
    )


def test_mixscape_control_only_annotations_are_complete():
    data = ad.AnnData(
        np.ones((4, 2)), obs=pd.DataFrame({"label": ["NT"] * 4}, index=list("abcd"))
    )
    data.layers["X_pert"] = data.X.copy()
    Mixscape().mixscape(data, "label", "NT")
    assert data.obs["mixscape_class_global"].tolist() == ["NT"] * 4
    assert data.obs["mixscape_class_p_ko"].tolist() == [0.0] * 4
    assert data.obs.columns[1:].tolist() == [
        "mixscape_class_p_ko",
        "mixscape_class",
        "mixscape_class_global",
    ]


@pytest.mark.parametrize("subsample_number", [900, None])
def test_heatmap_retains_small_subsets_and_returns_named_axes(subsample_number):
    labels = ["NT"] * 7 + ["test"] * 7
    classes = ["NT"] * 7 + ["test KO"] * 7
    values = np.log1p(np.arange(42).reshape(14, 3) % 9 + 1.0)
    data = ad.AnnData(
        values,
        obs=pd.DataFrame(
            {"label": labels, "mixscape_class": classes},
            index=[f"c{i}" for i in range(len(labels))],
        ),
    )
    axes = Mixscape().plot_heatmap(
        data,
        "label",
        "test",
        n_genes=2,
        subsample_number=subsample_number,
        return_fig=True,
    )
    assert axes["heatmap_ax"].images[0].get_array().shape == (14, 2)


def test_ungrouped_violin_keeps_requested_classes_in_each_feature_panel():
    data = ad.AnnData(
        np.arange(12).reshape(6, 2),
        obs=pd.DataFrame(
            {"mixscape_class": ["NT", "test"] * 3},
            index=[f"c{i}" for i in range(6)],
        ),
    )
    panels = Mixscape().plot_violin(
        data, "test", keys=["0", "1"], groupby=None, multi_panel=True, return_fig=True
    )
    assert [ax.get_title() for ax in panels.axes.flat] == ["0", "1"]
    for i, ax in enumerate(panels.axes.flat):
        np.testing.assert_array_equal(
            np.sort(ax.collections[-1].get_offsets()[:, 1]), [2 + i, 6 + i, 10 + i]
        )


def test_mixscale_singleton_uses_the_fallback_without_blocking_other_groups():
    values = np.log1p(np.arange(15).reshape(5, 3) + 1.0)
    data = ad.AnnData(
        values,
        obs=pd.DataFrame({"label": ["NT"] * 4 + ["singleton"]}, index=list("abcde")),
    )
    data.layers["X_pert"] = data.X.copy()
    Mixscale().mixscale(data, "label", "NT")
    assert data.obs["mixscale_score"].tolist() == [0.0, 0.0, 0.0, 0.0, 1.0]


@pytest.mark.parametrize(
    "split_label, key", [(1, "1"), ("donor/first", "donor%2Ffirst"), ("", "%")]
)
def test_mixscale_split_keys_can_round_trip_h5ad(tmp_path, split_label, key):
    values = np.array([[0.8], [1.5], [2.0], [3.1], [5.2], [6.3], [8.0], [7.0]])
    data = ad.AnnData(
        values,
        obs=pd.DataFrame(
            {"label": ["NT"] * 4 + ["test"] * 4, "study": [split_label] * len(values)},
            index=[f"c{i}" for i in range(len(values))],
        ),
    )
    data.layers["X_pert"] = data.X.copy()
    Mixscale().mixscale(
        data,
        "label",
        "NT",
        split_by="study",
        min_de_genes=1,
        de_genes_by_target={"test": ["0"]},
        test_method="logreg",  # Supplying fixed markers skips the marker method.
    )
    path = tmp_path / "scores.h5ad"
    with ad.settings.override(allow_write_nullable_strings=True):
        data.write_h5ad(path)
    restored = ad.read_h5ad(path)
    assert list(restored.uns["mixscale"]["test"]) == [key]
    np.testing.assert_array_equal(
        restored.obs["mixscale_score"], data.obs["mixscale_score"]
    )


@pytest.mark.parametrize("analyzer", [Mixscape(), Mixscale()])
def test_marker_tests_reject_methods_without_inference_columns(analyzer):
    data = ad.AnnData(
        np.arange(8).reshape(8, 1).astype(float),
        obs=pd.DataFrame({"label": ["NT"] * 4 + ["test"] * 4}, index=list("abcdefgh")),
    )
    data.layers["X_pert"] = data.X.copy()
    method = analyzer.mixscale if isinstance(analyzer, Mixscale) else analyzer.mixscape
    with pytest.raises(ValueError, match="require p-values"):
        method(data, "label", "NT", test_method="logreg")


@pytest.mark.parametrize("encoded", [False, True])
@pytest.mark.parametrize("faceted", [False, True])
def test_scores_plot_only_observed_categories(encoded, faceted, monkeypatch):
    monkeypatch.setenv("MPLBACKEND", "Agg")
    pytest.importorskip("seaborn")
    from matplotlib import pyplot as plt

    classes = pd.Categorical(
        ["NT"] * 4 + ["sample/A KO"] * 4,
        categories=["NT", "sample/A KO", "other KO"],
    )
    data = ad.AnnData(
        np.ones((8, 1)),
        obs=pd.DataFrame(
            {"mixscape_class": classes},
            index=[f"cell{i}" for i in range(8)],
        ),
    )
    targets = pd.Categorical(
        ["NT"] * 4 + ["sample/A"] * 4, categories=["NT", "sample/A", "other"]
    )
    frame = pd.DataFrame(
        {"pvec": np.linspace(0, 1, 8), "target": targets}, index=data.obs_names
    )
    if encoded:
        data.uns["mixscape_projection_keys_encoded"] = True
        data.uns["mixscape"] = {"sample%2FA": {"B%252F1": frame}}
    else:
        data.uns["mixscape"] = {"sample/A": {"B%2F1": frame}}
    figure = Mixscape().plot_perturbscore(
        data,
        "target",
        "sample/A",
        split_by="study" if faceted else None,
        return_fig=True,
    )
    assert figure.axes[0].get_title() == ("study = B%2F1" if faceted else "Density")
    assert figure.axes[0].collections
    pd.testing.assert_series_equal(
        data.obs["mixscape_class"],
        pd.Series(classes, index=data.obs_names, name="mixscape_class"),
    )
    plt.close(figure)
