import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
ad = pytest.importorskip("anndata")

from alphadiana.analysis.composition_visualization import (  # noqa: E402 - optional dependency guards must run first
    composition_boxplot_data,
    composition_dispersion_data,
    composition_effect_plot_data,
    composition_stack_data,
    plot_composition_boxplots,
    plot_composition_dispersion,
    plot_composition_effects,
)


@pytest.fixture
def counts():
    return ad.AnnData(
        np.array([[5, 3, 2], [0, 5, 15], [9, 1, 0]]),
        obs=pd.DataFrame(
            {"group": pd.Categorical(["a", "a", "b"], categories=["b", "a"])},
            index=["s1", "s2", "s3"],
        ),
        var=pd.DataFrame(index=pd.Index(["B", "T", "other"], name="type")),
    )


def test_stack_percentages_weight_by_cell_counts(counts):
    source = composition_stack_data(counts, feature="group")
    assert source.index.tolist() == ["b", "a"]
    np.testing.assert_allclose(
        source.to_numpy(), [[90, 10, 0], [100 / 6, 80 / 3, 170 / 3]]
    )


def test_missing_count_leaves_the_sample_proportions_undefined(counts):
    counts.X = counts.X.astype(float)
    counts.X[0, 2] = np.nan
    assert composition_stack_data(counts).loc["s1"].isna().all()


def test_box_log10_uses_half_for_zero_integer_counts(counts):
    counts.obs["B"] = counts.obs["group"]
    source = composition_boxplot_data(
        counts, feature="B", y_scale="log10", cell_types=["B"]
    )
    assert source["B"].tolist() == ["a", "a", "b"]
    np.testing.assert_array_equal(source["log10(count)"], np.log10([5, 0.5, 9]))
    assert counts.X[1, 0] == 0


def test_dispersion_uses_original_presence_and_tracks_figure(counts):
    source = composition_dispersion_data(counts, abundant_threshold=0.7)
    np.testing.assert_allclose(source["Presence"], [2 / 3, 1, 2 / 3])
    assert source["Is abundant"].tolist() == [False, True, False]
    pytest.importorskip("seaborn")
    plt = pytest.importorskip("matplotlib.pyplot")
    fig = plt.figure()
    axes = fig.subfigures(1, 2)[0].subplots()
    assert plot_composition_dispersion(counts, label_cell_types=False, ax=axes) is fig
    plt.close(fig)


def test_effect_plot_source_reads_saved_values_without_changing_fit(counts):
    counts.uns["scCODA_params"] = {
        "sample_names": counts.obs_names.tolist(),
        "cell_type_names": counts.var_names.tolist(),
        "covariate_names": ["group[T.a]"],
        "mcmc": {"samples": {}},
    }
    key = "effect_df_group[T.a]"
    counts.varm[key] = pd.DataFrame(
        {"log2-fold change": [0, 0.25, -0.2]}, index=counts.var_names
    )
    data = composition_effect_plot_data(counts, covariates="group")
    assert data["Cell Type"].tolist() == ["T", "other"]
    assert data["value"].tolist() == [0.25, -0.2]
    assert counts.var_names.name == "type"
    assert counts.varm[key].index.name == "type"


def test_single_covariate_grouped_effect_figure(counts):
    pytest.importorskip("seaborn")
    plt = pytest.importorskip("matplotlib.pyplot")
    counts.uns["scCODA_params"] = {
        "sample_names": counts.obs_names.tolist(),
        "cell_type_names": counts.var_names.tolist(),
        "covariate_names": ["group[T.a]"],
        "mcmc": {"samples": {}},
    }
    counts.varm["effect_df_group[T.a]"] = pd.DataFrame(
        {"log2-fold change": [0, 0.25, -0.2]}, index=counts.var_names
    )
    figure = plot_composition_effects(counts, plot_facets=False)
    ax = figure.axes[0]
    assert ax.get_title() == "group[T.a]"
    assert [label.get_text() for label in ax.get_xticklabels()] == ["T", "other"]
    plt.close(figure)


def test_box_facets_support_named_hue_and_dpi(counts):
    pytest.importorskip("seaborn")
    plt = pytest.importorskip("matplotlib.pyplot")
    figure = plot_composition_boxplots(
        counts,
        feature="group",
        plot_facets=True,
        add_dots=True,
        args_boxplot={"hue": "group"},
        args_swarmplot={"hue": "group"},
        show_legend=False,
        dpi=190,
    )
    assert figure.dpi == 190
    assert len(figure.axes) == 3
    assert all(ax.get_legend() is None for ax in figure.axes)
    plt.close(figure)


def test_effect_selection_ignores_missing_values_when_dropping_zero_covariates(counts):
    counts.uns["scCODA_params"] = {
        "sample_names": counts.obs_names.tolist(),
        "cell_type_names": counts.var_names.tolist(),
        "covariate_names": ["group[T.a]", "unused"],
        "mcmc": {"samples": {}},
    }
    counts.varm["effect_df_group[T.a]"] = pd.DataFrame(
        {"HDI 3%": [0, 0.5, -0.2]}, index=counts.var_names
    )
    counts.varm["effect_df_unused"] = pd.DataFrame(
        {"HDI 3%": [0, np.nan, np.nan]}, index=counts.var_names
    )
    source = composition_effect_plot_data(
        counts, parameter="HDI 3%", plot_zero_covariate=False
    )
    assert source["Covariate"].unique().tolist() == ["group[T.a]"]


def test_faceted_effects_keep_pinned_order_with_zero_covariates():
    names = ["zero", *(f"t_{i:02}" for i in range(1, 51))]
    counts = ad.AnnData(
        np.zeros((1, len(names))),
        obs=pd.DataFrame(index=["sample"]),
        var=pd.DataFrame(index=names),
    )
    covariates = ["zero_1", "signal", "zero_2"]
    counts.uns["scCODA_params"] = {
        "sample_names": counts.obs_names.tolist(),
        "cell_type_names": names,
        "covariate_names": covariates,
        "mcmc": {"samples": {}},
    }
    key = "log2-fold change"
    values = np.zeros(len(names))
    values[[0, 6, 29, 31, 32, 34, 35, 36, 37]] = 1
    for name in covariates:
        counts.varm[f"effect_df_{name}"] = pd.DataFrame(
            {key: values if name == "signal" else 0}, index=names
        )

    source = composition_effect_plot_data(counts, plot_facets=True)
    assert source["Covariate"].unique().tolist() == covariates
    assert set(source["Cell Type"]) == {names[i] for i in np.flatnonzero(values)}
    assert not source.duplicated(["Covariate", "Cell Type"]).any()
    assert source.index.tolist() == list(range(len(source)))
    assert source.loc[source["Covariate"].eq("signal"), "Cell Type"].tolist() != [
        names[i] for i in np.flatnonzero(values)
    ]
    stable = composition_effect_plot_data(counts)
    assert stable.index.tolist() == list(range(len(stable)))
    assert stable.loc[stable["Covariate"].eq("signal"), "Cell Type"].tolist() == [
        names[i] for i in np.flatnonzero(values)
    ]
