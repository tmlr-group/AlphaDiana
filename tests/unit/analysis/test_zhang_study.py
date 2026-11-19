import numpy as np
import pandas as pd
import pytest

ad = pytest.importorskip("anndata")

from alphadiana.analysis.zhang_study import (
    plot_zhang_distances,
    zhang_group_distances,
    zhang_treatment_cohorts,
)


def test_treatment_distances_keep_only_shared_clusters_and_align_group_order():
    obs = pd.DataFrame(
        {
            "Treatment": ["Chemo"] * 3 + ["Anti-PD-L1+Chemo"] * 3,
            "Group": ["Post", "Pre", "Post", "Pre", "Post", "Pre"],
            "Cluster": [
                "shared",
                "shared",
                "post-only",
                "shared",
                "shared",
                "pre-only",
            ],
        },
        index=[f"cell{i}" for i in range(6)],
    )
    values = np.array([[3.0], [1.0], [80.0], [3.0], [6.0], [100.0]])
    cells = ad.AnnData(X=values, obs=obs, obsm={"X_pca": values})
    cohorts = zhang_treatment_cohorts(cells)
    assert [cohort.obs_names.tolist() for cohort in cohorts.values()] == [
        ["cell0", "cell1"],
        ["cell3", "cell4"],
    ]
    tables = zhang_group_distances(cells)
    for table in tables.values():
        assert table.index.tolist() == table.columns.tolist() == ["Post", "Pre"]
    np.testing.assert_array_equal(tables["Chemo"], [[0, 4], [4, 0]])
    np.testing.assert_array_equal(tables["Anti-PD-L1+Chemo"], [[0, 9], [9, 0]])
    figures = plot_zhang_distances(tables)
    scales = [figure.axes[0].collections[0].get_clim() for figure in figures.values()]
    assert scales == [(0, tables["All"].to_numpy().max())] * 3
