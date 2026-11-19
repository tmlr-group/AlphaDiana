"""Mixscape classification and diagnostic plots for observed cell profiles."""

from __future__ import annotations

import math
import warnings
from collections import OrderedDict
from typing import TYPE_CHECKING, Literal
from urllib.parse import unquote

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import scanpy as sc
import seaborn as sns
from fast_array_utils.conv import to_dense
from pandas.errors import PerformanceWarning
from scanpy import get
from scanpy._utils import check_use_raw, sanitize_anndata
from scanpy.plotting.legacy import _utils
from scipy.special import expit
from scipy.stats import norm

from alphadiana.analysis._efficacy_signatures import (
    MarkerTest,
    PerturbationEfficacyAnalyzer,
    RankGenesMethod,
    _projection_key,
    _projection_keys,
    _subset_rows_cols,
)
from alphadiana.analysis._mixscape_mixture import (
    _EM_MAX_ITER,
    _EM_TOL,
    MixscapeGaussianMixture,
    _mixscape_gmm_fit,
)

# Adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from anndata import AnnData
    from matplotlib.axes import Axes
    from matplotlib.colors import Colormap
    from matplotlib.pyplot import Figure
    from seaborn.axisgrid import FacetGrid


class Mixscape(PerturbationEfficacyAnalyzer):
    """Identify perturbation effects in CRISPR screens by separating cells into perturbation groups."""

    def mixscape(
        self,
        adata: AnnData,
        pert_key: str,
        control: str,
        *,
        new_class_name: str = "mixscape_class",
        layer: str | None = None,
        min_de_genes: int = 5,
        min_cells: int = 5,
        logfc_threshold: float = 0.25,
        de_layer: str | None = None,
        test_method: MarkerTest = "wilcoxon",
        iter_num: int = 10,
        scale: bool = True,
        split_by: str | None = None,
        pval_cutoff: float = 5e-2,
        perturbation_type: str = "KO",
        non_perturbed_label: str = "NP",
        random_state: int | None = 0,
        copy: bool = False,
        **gmmkwargs,
    ):
        """Identify perturbed and non-perturbed gRNA expressing cells that accounts for multiple treatments/conditions/chemical perturbations.

        The implementation resembles https://satijalab.org/seurat/reference/runmixscape.

        Args:
            adata: The annotated data object.
            pert_key: The column of `.obs` with target gene labels.
            control: Control category from the `labels` column.
            new_class_name: Name of mixscape classification to be stored in `.obs`.
            layer: Key from adata.layers whose value will be used to perform tests on. Default is using `.layers["X_pert"]`.
            min_de_genes: Required number of genes that are differentially expressed for method to separate perturbed and non-perturbed cells.
            min_cells: Minimum number of cells in a target gene class. If fewer cells remain assigned during classification, all are assigned `non_perturbed_label`.
            logfc_threshold: Limit testing to genes which show, on average, at least X-fold difference (log-scale) between the two groups of cells.
            de_layer: Layer to use for identifying differentially expressed genes. If `None`, adata.X is used.
                This expression must be log1p-normalized for Seurat-style fold-change filtering.
                Marker selection uses a 10% detection filter, Bonferroni correction, and at least 3 cells per group.
            test_method: Method to use for differential expression testing.
            iter_num: Number of normalmixEM iterations to run if convergence does not occur.
            scale: Scale the data specified in `layer` before running the GaussianMixture model on it.
            split_by: Provide `.obs` column with experimental condition/cell type annotation, if perturbations are condition/cell type-specific.
            pval_cutoff: P-value cut-off for selection of significantly DE genes.
            perturbation_type: specify type of CRISPR perturbation expected for labeling mixscape classifications.
            non_perturbed_label: Label of cells classified as non-perturbed.
            random_state: Random seed for the GaussianMixture model.
            copy: Determines whether a copy of the `adata` is returned.
            **gmmkwargs: Passed to custom implementation of scikit-learn Gaussian Mixture Model.

        Returns:
            If `copy=True`, returns the copy of `adata` with the classification result in `.obs`.
            Otherwise, writes the results directly to `.obs` of the provided `adata`.

            - mixscape_class: pandas.Series (`adata.obs['mixscape_class']`).
              Classification result with cells being either classified as perturbed (KO, by default) or non-perturbed (NP, by default) based on their target gene class.

            - mixscape_class_global: pandas.Series (`adata.obs['mixscape_class_global']`).
              Global classification result (perturbed, non-perturbed or control).

            - mixscape_class_p_ko: pandas.Series (`adata.obs['mixscape_class_p_ko']`).
              Posterior probabilities used to determine if a cell is KO (default).
              Name of this item will change to match perturbation_type parameter setting. (>0.5) or NP.

        """
        if copy:
            adata = adata.copy()

        obs = adata.obs
        split_masks: list[np.ndarray | pd.Series]
        if split_by is None:
            split_masks = [np.full(adata.n_obs, True, dtype=bool)]
            categories = ["all"]
        else:
            split_obs = obs[split_by]
            categories = list(split_obs.unique())
            split_masks = [split_obs == category for category in categories]

        projection_keys = _projection_keys(categories)
        perturbation_markers = self._get_perturbation_markers(
            adata=adata,
            split_masks=split_masks,
            categories=categories,
            pert_key=pert_key,
            control=control,
            layer=de_layer,
            pval_cutoff=pval_cutoff,
            min_de_genes=min_de_genes,
            logfc_threshold=logfc_threshold,
            test_method=test_method,
        )

        adata_comp = adata
        if layer is not None:
            X = adata_comp.layers[layer]
        else:
            try:
                X = adata_comp.layers["X_pert"]
            except KeyError:
                raise KeyError(
                    "No 'X_pert' found in .layers! Please run perturbation_signature first to calculate perturbation signature!"
                ) from None

        gv_list: dict[str, dict] = {}
        pert_labels = obs[pert_key].to_numpy()
        initial = obs[pert_key].astype(str)
        classes = initial.to_numpy(dtype=object, copy=True)
        post_probs = np.zeros(adata.n_obs)
        for split, split_mask in enumerate(split_masks):
            category = categories[split]
            split_cells = np.asarray(split_mask)
            gene_targets = list(
                set(adata[split_mask].obs[pert_key]).difference([control])
            )
            nt_cells = (pert_labels == control) & split_cells
            for gene in gene_targets:
                post_prob = 0
                orig_guide_cells = (pert_labels == gene) & split_cells
                orig_guide_rows = np.flatnonzero(orig_guide_cells)
                all_rows = np.flatnonzero(orig_guide_cells | nt_cells)

                if len(perturbation_markers[(category, gene)]) == 0:
                    classes[orig_guide_rows] = f"{gene} {non_perturbed_label}"

                else:
                    de_genes = perturbation_markers[(category, gene)]
                    de_genes_indices = np.where(
                        np.isin(adata.var_names, list(de_genes))
                    )[0]

                    dat = to_dense(
                        _subset_rows_cols(X, all_rows, de_genes_indices)
                    ).astype(np.float64)
                    if scale:
                        dat = sc.pp.scale(dat)

                    converged = False
                    n_iter = 0
                    gene_rows_elsewhere = np.flatnonzero(
                        (classes == gene) & split_cells & ~orig_guide_cells
                    )
                    old_classes = classes[orig_guide_rows]
                    all_cells_index = obs.index[all_rows]
                    orig_guide_cells_dat_idx = np.flatnonzero(
                        orig_guide_cells[all_rows]
                    )
                    nt_cells_dat_idx = np.flatnonzero(nt_cells[all_rows])
                    nt_cells_mean = np.mean(dat[nt_cells_dat_idx], axis=0)

                    while not converged and n_iter < iter_num:
                        # Get all cells in current split&Gene
                        guide_in_orig = classes[orig_guide_rows] == gene
                        guide_rows = orig_guide_rows[guide_in_orig]
                        guide_cells_dat_idx = orig_guide_cells_dat_idx[guide_in_orig]

                        # get average value for each gene over all selected cells
                        # all cells in current split&Gene minus all NT cells in current split
                        # Each row is for each cell, each column is for each gene, get mean for each column
                        guide_cells_mean = np.mean(dat[guide_cells_dat_idx], axis=0)
                        vec = guide_cells_mean - nt_cells_mean

                        # project cells onto the perturbation vector
                        pvec = np.dot(dat, vec) / np.dot(vec, vec)
                        pvec = pd.Series(
                            np.asarray(pvec).flatten(), index=all_cells_index
                        )

                        if n_iter == 0:
                            gv = pd.DataFrame(columns=["pvec", pert_key])
                            gv["pvec"] = pvec
                            gv[pert_key] = control
                            gv.loc[
                                np.isin(np.arange(all_rows.size), guide_cells_dat_idx),
                                pert_key,
                            ] = gene
                            gv_list.setdefault(_projection_key(gene), {})[
                                projection_keys[split]
                            ] = gv

                        nt_pvec = pvec.iloc[nt_cells_dat_idx]
                        guide_pvec = pvec.iloc[guide_cells_dat_idx]
                        means_init = np.array([[nt_pvec.mean()], [guide_pvec.mean()]])
                        std_init = np.array([nt_pvec.std(), guide_pvec.std()])
                        if gmmkwargs:
                            mm = MixscapeGaussianMixture(
                                n_components=2,
                                covariance_type="spherical",
                                means_init=means_init,
                                precisions_init=1 / (std_init**2),
                                random_state=random_state,
                                tol=_EM_TOL,
                                max_iter=_EM_MAX_ITER,
                                fixed_means=[nt_pvec.mean(), None],
                                fixed_covariances=[nt_pvec.std() ** 2, None],
                                **gmmkwargs,
                            ).fit(np.asarray(pvec).reshape(-1, 1))
                            means, sds = mm.means_.ravel(), np.sqrt(mm.covariances_)
                        else:
                            means, sds = _mixscape_gmm_fit(
                                pvec.to_numpy(dtype=np.float64),
                                means_init=means_init.ravel().astype(np.float64),
                                precisions_init=1 / (std_init.astype(np.float64) ** 2),
                                random_state=random_state,
                            )
                        guide_pvec_orig = np.asarray(pvec)[orig_guide_cells_dat_idx]
                        post_prob = expit(
                            norm.logpdf(guide_pvec_orig, means[1], sds[1])
                            - norm.logpdf(guide_pvec_orig, means[0], sds[0])
                        )

                        # based on the posterior probability, assign cells to the two classes
                        ko_mask = post_prob > 0.5
                        classes[orig_guide_rows[ko_mask]] = gene
                        classes[orig_guide_rows[~ko_mask]] = (
                            f"{gene} {non_perturbed_label}"
                        )

                        current_classes = classes[orig_guide_rows]
                        if (
                            gene_rows_elsewhere.size + (current_classes == gene).sum()
                            < min_cells
                        ):
                            classes[gene_rows_elsewhere] = non_perturbed_label
                            classes[guide_rows] = non_perturbed_label
                            converged = True
                            current_classes = classes[orig_guide_rows]
                        if (current_classes == old_classes).all():
                            converged = True
                        old_classes = current_classes

                        n_iter += 1

                    classes[(classes == gene) & split_cells] = (
                        f"{gene} {perturbation_type}"
                    )

                post_probs[orig_guide_rows] = post_prob
        obs[f"{new_class_name}_p_{perturbation_type.lower()}"] = post_probs
        obs[new_class_name] = pd.Series(classes, index=obs.index, dtype=initial.dtype)
        perturbed = classes == np.char.add(
            pert_labels.astype(str), f" {perturbation_type}"
        )
        obs[f"{new_class_name}_global"] = np.where(
            pert_labels == control,
            control,
            np.where(perturbed, perturbation_type, non_perturbed_label),
        )
        adata.uns["mixscape"] = gv_list
        if any("%" in key for key in gv_list) or any(
            "%" in split for projections in gv_list.values() for split in projections
        ):
            adata.uns["mixscape_projection_keys_encoded"] = True
        else:
            adata.uns.pop("mixscape_projection_keys_encoded", None)

        if copy:
            return adata

    def lda(
        self,
        adata: AnnData,
        pert_key: str,
        control: str,
        *,
        mixscape_class_global: str = "mixscape_class_global",
        layer: str | None = None,
        n_comps: int | None = 10,
        min_de_genes: int = 5,
        logfc_threshold: float = 0.25,
        test_method: MarkerTest = "wilcoxon",
        split_by: str | None = None,
        pval_cutoff: float = 5e-2,
        perturbation_type: str = "KO",
        copy: bool = False,
    ):
        """Linear Discriminant Analysis on pooled CRISPR screen data. Requires `Mixscape.mixscape()` to be run first.

        Args:
            adata: The annotated data object.
            pert_key: The column of `.obs` with target gene labels.
            control: Control category from the `pert_key` column.
            mixscape_class_global: The column of `.obs` with mixscape global classification result (perturbed, NP or NT).
            layer: Layer to use for identifying differentially expressed genes. If `None`, adata.X is used.
                This expression must be log1p-normalized for Seurat-style fold-change filtering.
                Marker selection uses a 10% detection filter, Bonferroni correction, and at least 3 cells per group.
            n_comps: Number of principal components to use.
            min_de_genes: Required number of genes that are differentially expressed for method to separate perturbed and non-perturbed cells.
            logfc_threshold: Limit testing to genes which show, on average, at least X-fold difference (log-scale) between the two groups of cells.
            test_method: Method to use for differential expression testing.
            split_by: Provide `.obs` column with experimental condition/cell type annotation, if perturbations are condition/cell type-specific.
            pval_cutoff: P-value cut-off for selection of significantly DE genes.
            perturbation_type: Specify type of CRISPR perturbation expected for labeling mixscape classifications.
            copy: Determines whether a copy of the `adata` is returned.

        Returns:
            If `copy=True`, returns the copy of `adata` with the LDA result in `.uns`.
            Otherwise, writes the results directly to `.uns` of the provided `adata`.

            mixscape_lda: numpy.ndarray (`adata.uns['mixscape_lda']`).
            LDA result.

        """
        if copy:
            adata = adata.copy()
        from sklearn.discriminant_analysis import LinearDiscriminantAnalysis

        if mixscape_class_global not in adata.obs:
            raise ValueError("Please run `Mixscape.mixscape` first.")
        split_masks: list[np.ndarray | pd.Series]
        if split_by is None:
            split_masks = [np.full(adata.n_obs, True, dtype=bool)]
            categories = ["all"]
        else:
            split_obs = adata.obs[split_by]
            categories = list(split_obs.unique())
            split_masks = [split_obs == category for category in categories]

        # determine gene sets across all splits/groups through differential gene expression
        perturbation_markers = self._get_perturbation_markers(
            adata=adata,
            split_masks=split_masks,
            categories=categories,
            pert_key=pert_key,
            control=control,
            layer=layer,
            pval_cutoff=pval_cutoff,
            min_de_genes=min_de_genes,
            logfc_threshold=logfc_threshold,
            test_method=test_method,
        )
        subset_cells = (adata.obs[mixscape_class_global] == perturbation_type) | (
            adata.obs[pert_key] == control
        )
        adata_subset = adata[subset_cells]
        X_subset = adata_subset.X
        X = X_subset - X_subset.mean(0)
        pert_labels = adata.obs[pert_key]
        components: dict[str, np.ndarray] = {}
        # performs PCA on each mixscape class separately and projects each subspace onto all cells in the data.
        for (_, gene), markers in perturbation_markers.items():
            if len(markers) == 0 or gene in components:
                continue
            gene_rows = np.flatnonzero(
                subset_cells & ((pert_labels == gene) | (pert_labels == control))
            )
            gene_subset = sc.AnnData(X=adata.X[gene_rows], var=adata.var.copy())
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                sc.pp.scale(gene_subset)
            sc.tl.pca(gene_subset, n_comps=n_comps)
            components[gene] = gene_subset.varm["PCs"]
        # project cells into PCA space of gene_subset
        projected_pcs_array = np.asarray(
            np.dot(X, np.concatenate(list(components.values()), axis=1))
        )

        clf = LinearDiscriminantAnalysis(
            n_components=len(np.unique(adata_subset.obs[pert_key])) - 1
        )
        clf.fit(projected_pcs_array, adata_subset.obs[pert_key])
        cell_embeddings = clf.transform(projected_pcs_array)
        adata.uns["mixscape_lda"] = cell_embeddings

        if copy:
            return adata

    def plot_barplot(  # pragma: no cover
        self,
        adata: AnnData,
        guide_rna_column: str,
        *,
        mixscape_class_global: str = "mixscape_class_global",
        control: str = "NT",
        perturbation_type: str = "KO",
        non_perturbed_label: str = "NP",
        palette: Mapping[str, str] | None = None,
        axis_text_x_size: int = 8,
        axis_text_y_size: int = 6,
        axis_title_size: int = 8,
        legend_title_size: int = 8,
        legend_text_size: int = 8,
        legend_bbox_to_anchor: tuple[float, float] | None = None,
        figsize: tuple[float, float] = (25, 25),
        return_fig: bool = False,
    ) -> Figure | None:
        """Barplot to visualize perturbation scores calculated by the `mixscape` function.

        Args:
            adata: The annotated data object.
            guide_rna_column: The column of `.obs` with guide RNA labels. The target gene labels.
                              The format must be <gene_target>g<#>. Examples are 'STAT2g1' and 'ATF2g1'.
            mixscape_class_global: The column of `.obs` with mixscape global classification result.
            control: Control category used in the Mixscape classification.
            perturbation_type: Perturbation class label used in the Mixscape classification.
            non_perturbed_label: Non-perturbed class label used in the Mixscape classification.
            palette: Colors of the control, non-perturbed and perturbed classes.
                     Defaults to grey, light grey and salmon.
            axis_text_x_size: Size of the x-axis text.
            axis_text_y_size: Size of the y-axis text.
            axis_title_size: Size of the axis title.
            legend_title_size: Size of the legend title.
            legend_text_size: Size of the legend text.
            legend_bbox_to_anchor: The bbox that the legend will be anchored.
            figsize: The size of the figure.

        Returns:
            If `return_fig` is `True`, returns the figure, otherwise `None`.

        """
        if mixscape_class_global not in adata.obs:
            raise ValueError("Please run the `mixscape` function first.")
        obs = adata.obs
        count = pd.crosstab(
            index=obs[mixscape_class_global], columns=obs[guide_rna_column]
        )
        if perturbation_type not in count.index:
            raise ValueError(
                f"No cells are classified as {perturbation_type!r} in `.obs[{mixscape_class_global!r}]`."
            )
        all_cells_percentage = pd.melt(
            count / count.sum(), ignore_index=False
        ).reset_index()
        perturbed_cells_percentage = all_cells_percentage[
            all_cells_percentage[mixscape_class_global] == perturbation_type
        ]
        perturbed_cells_percentage = perturbed_cells_percentage.sort_values(
            "value", ascending=False
        )

        new_levels = perturbed_cells_percentage[guide_rna_column]
        all_cells_percentage[guide_rna_column] = pd.Categorical(
            all_cells_percentage[guide_rna_column], categories=new_levels, ordered=False
        )
        all_cells_percentage[mixscape_class_global] = pd.Categorical(
            all_cells_percentage[mixscape_class_global],
            categories=[control, non_perturbed_label, perturbation_type],
            ordered=False,
        )
        gene_guide = all_cells_percentage[guide_rna_column].str.rsplit(
            "g", n=1, expand=True
        )
        all_cells_percentage["gene"] = gene_guide[0]
        all_cells_percentage["guide_number"] = "g" + gene_guide[1]
        perturbed_cells = all_cells_percentage[all_cells_percentage["gene"] != control]

        if palette is None:
            palette = {
                perturbation_type: "salmon",
                non_perturbed_label: "lightgray",
                control: "grey",
            }
        unique_genes = perturbed_cells["gene"].unique()
        fig, axs = plt.subplots(
            math.ceil(len(unique_genes) / 5),
            5,
            figsize=figsize,
            sharey=True,
            squeeze=False,
        )
        for ax, gene in zip(axs.flat, unique_genes, strict=False):
            grouped_df = (
                perturbed_cells[perturbed_cells["gene"] == gene]
                .groupby(["guide_number", mixscape_class_global], observed=False)[
                    "value"
                ]
                .sum()
                .unstack()
            )
            grouped_df.plot(
                kind="bar",
                stacked=True,
                color=[palette[col] for col in grouped_df.columns],
                ax=ax,
                width=0.8,
                legend=False,
            )
            ax.set_title(
                gene,
                bbox={"facecolor": "white", "edgecolor": "black", "pad": 1},
                fontsize=axis_title_size,
            )
            ax.set(xlabel="sgRNA", ylabel="% of cells")
            sns.despine(ax=ax, top=True, right=True, left=False, bottom=False)
            ax.set_xticks(
                ax.get_xticks(),
                ax.get_xticklabels(),
                rotation=0,
                ha="right",
                fontsize=axis_text_x_size,
            )
            ax.set_yticks(
                ax.get_yticks(),
                ax.get_yticklabels(),
                rotation=0,
                fontsize=axis_text_y_size,
            )
            ax.legend(
                title="Mixscape Class",
                loc="center right",
                bbox_to_anchor=legend_bbox_to_anchor,
                frameon=True,
                fontsize=legend_text_size,
                title_fontsize=legend_title_size,
            )

        for ax in axs.flat[len(unique_genes) :]:
            ax.set_visible(False)

        fig.subplots_adjust(right=0.8)
        fig.subplots_adjust(hspace=0.5, wspace=0.5)
        plt.tight_layout()

        if return_fig:
            return fig
        plt.show()
        return None

    def plot_heatmap(  # pragma: no cover
        self,
        adata: AnnData,
        pert_key: str,
        target_gene: str,
        control: str = "NT",
        *,
        mixscape_class: str = "mixscape_class",
        layer: str | None = None,
        method: RankGenesMethod = "wilcoxon",
        n_genes: int = 20,
        subsample_number: int | None = 900,
        random_state: int = 0,
        vmin: float | None = -2,
        vmax: float | None = 2,
        return_fig: bool = False,
        **kwds,
    ) -> dict[str, Axes] | None:
        """Heatmap plot using mixscape results. Requires `Mixscape.mixscape()` to be run first.

        Args:
            adata: The annotated data object.
            pert_key: The column of `.obs` with target gene labels.
            target_gene: Target gene name to visualize heatmap for.
            control: Control category from the `pert_key` column.
            mixscape_class: The column of `.obs` with the mixscape classification result.
            layer: Key from `adata.layers` whose value will be used to perform tests on.
            method: The default method is 'wilcoxon', see `method` parameter in `scanpy.tl.rank_genes_groups` for more options.
            n_genes: Number of top genes to show.
            subsample_number: Subsample to this number of observations.
            random_state: Seed for the subsampling.
            vmin: The value representing the lower limit of the color scale. Values smaller than vmin are plotted with the same color as vmin.
            vmax: The value representing the upper limit of the color scale. Values larger than vmax are plotted with the same color as vmax.
            **kwds: Additional arguments to `scanpy.pl.rank_genes_groups_heatmap`.

        Returns:
            If `return_fig` is `True`, returns Scanpy's named axes, otherwise `None`.

        """
        if mixscape_class not in adata.obs:
            raise ValueError("Please run `Mixscape.mixscape` first.")
        adata_subset = adata[
            (adata.obs[pert_key] == target_gene) | (adata.obs[pert_key] == control)
        ].copy()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            warnings.simplefilter("ignore", PerformanceWarning)
            warnings.simplefilter("ignore", UserWarning)
            sc.tl.rank_genes_groups(
                adata_subset, layer=layer, groupby=pert_key, method=method
            )
            sc.pp.scale(adata_subset, max_value=vmax)
        if subsample_number is not None and subsample_number <= adata_subset.n_obs:
            sc.pp.sample(adata_subset, n=subsample_number, rng=random_state)

        fig = sc.pl.legacy.rank_genes_groups_heatmap(
            adata_subset,
            groupby=mixscape_class,
            vmin=vmin,
            vmax=vmax,
            n_genes=n_genes,
            groups=adata_subset[adata_subset.obs[pert_key] == control]
            .obs[mixscape_class]
            .unique()
            .tolist(),
            show=False,
            **kwds,
        )

        if return_fig:
            return fig
        plt.show()
        return None

    def plot_perturbscore(  # pragma: no cover
        self,
        adata: AnnData,
        pert_key: str,
        target_gene: str,
        *,
        mixscape_class: str = "mixscape_class",
        color: str = "orange",
        palette: dict[str, str] | None = None,
        split_by: str | None = None,
        before_mixscape: bool = False,
        perturbation_type: str = "KO",
        non_perturbed_label: str = "NP",
        return_fig: bool = False,
    ) -> Figure | None:
        """Density plots to visualize perturbation scores calculated by the `Mixscape.mixscape` function.

        Requires `Mixscape.mixscape` to be run first.

        https://satijalab.org/seurat/reference/plotperturbscore

        Args:
            adata: The annotated data object.
            pert_key: The column of `.obs` with target gene labels.
            target_gene: Target gene name to visualize perturbation scores for.
            mixscape_class: The column of `.obs` with mixscape classifications.
            color: Specify color of target gene class or knockout cell class. For control non-targeting and non-perturbed cells, colors are set to different shades of grey.
            palette: Optional full color palette to overwrite all colors.
            split_by: Provide the column `.obs` if multiple biological replicates exist to calculate
                      the perturbation signature for every replicate separately.
            before_mixscape: Option to split densities based on mixscape classification (default) or original target gene classification.
                             Default is set to NULL and plots cells by original class ID.
            perturbation_type: Specify type of CRISPR perturbation expected for labeling mixscape classifications.
            non_perturbed_label: Non-perturbed class label used in the Mixscape classification.

        Returns:
            If `return_fig` is `True`, returns the figure, otherwise `None`.

        """
        if "mixscape" not in adata.uns:
            raise ValueError("Please run the `mixscape` function first.")
        perturbation_score: pd.DataFrame | None = None
        encoded = adata.uns.get("mixscape_projection_keys_encoded", False)
        target_key = _projection_key(target_gene) if encoded else target_gene
        projections = adata.uns["mixscape"][target_key]
        for key, values in projections.items():
            perturbation_score_temp = values.copy()
            if split_by is not None:
                split_label = ("" if key == "%" else unquote(key)) if encoded else key
                perturbation_score_temp[split_by] = split_label
            if perturbation_score is None:
                perturbation_score = perturbation_score_temp
            else:
                perturbation_score = pd.concat(
                    [perturbation_score, perturbation_score_temp]
                )
        perturbation_score["mix"] = adata.obs[mixscape_class][perturbation_score.index]
        for column in (pert_key, "mix"):
            if isinstance(perturbation_score[column].dtype, pd.CategoricalDtype):
                perturbation_score[column] = perturbation_score[
                    column
                ].cat.remove_unused_categories()
        gd = next(iter(set(perturbation_score[pert_key]).difference({target_gene})))

        # If before_mixscape is True, split densities based on original target gene classification
        if before_mixscape is True:
            if palette is None:
                palette = {gd: "#7d7d7d", target_gene: color}
            probe, axis = plt.subplots()
            plot_dens = sns.kdeplot(
                data=perturbation_score,
                x="pvec",
                hue=pert_key,
                fill=False,
                common_norm=False,
                ax=axis,
            )
            density_maxima = []
            for line in plot_dens.get_lines():
                density = np.asarray(line.get_ydata(), dtype=float)
                if density.size:
                    density_maxima.append(float(np.nanmax(density)))
            top_r = max(density_maxima, default=1.0)
            plt.close(probe)
            perturbation_score["y_jitter"] = perturbation_score["pvec"]
            rng = np.random.default_rng()
            perturbation_score.loc[perturbation_score[pert_key] == gd, "y_jitter"] = (
                rng.uniform(
                    low=0.001,
                    high=top_r / 10,
                    size=sum(perturbation_score[pert_key] == gd),
                )
            )
            perturbation_score.loc[
                perturbation_score[pert_key] == target_gene, "y_jitter"
            ] = rng.uniform(
                low=-top_r / 10,
                high=0,
                size=sum(perturbation_score[pert_key] == target_gene),
            )
            # If split_by is provided, split densities based on the split_by
            if split_by is not None:
                sns.set_theme(style="whitegrid")
                g = sns.FacetGrid(
                    data=perturbation_score,
                    col=split_by,
                    hue=pert_key,
                    palette=palette,
                    height=5,
                    sharey=False,
                )
                g.map(sns.kdeplot, "pvec", fill=True, common_norm=False)
                g.map(sns.scatterplot, "pvec", "y_jitter", s=10, alpha=0.5)
                g.set_axis_labels("Perturbation score", "Cell density")
                g.add_legend(title=pert_key, fontsize=14, title_fontsize=16)
                g.despine(left=True)

            # If split_by is not provided, create a single plot
            else:
                sns.set_theme(style="whitegrid")
                plt.figure()
                sns.kdeplot(
                    data=perturbation_score,
                    x="pvec",
                    hue=pert_key,
                    fill=True,
                    common_norm=False,
                    palette=palette,
                )
                sns.scatterplot(
                    data=perturbation_score,
                    x="pvec",
                    y="y_jitter",
                    hue=pert_key,
                    palette=palette,
                    s=10,
                    alpha=0.5,
                )
                plt.xlabel("Perturbation score", fontsize=16)
                plt.ylabel("Cell density", fontsize=16)
                plt.title("Density Plot", fontsize=18)
                plt.legend(title=pert_key, title_fontsize=14, fontsize=12)
                sns.despine()

        # If before_mixscape is False, split densities based on mixscape classifications
        else:
            if palette is None:
                palette = {
                    gd: "#7d7d7d",
                    f"{target_gene} {non_perturbed_label}": "#c9c9c9",
                    f"{target_gene} {perturbation_type}": color,
                }
            probe, axis = plt.subplots()
            plot_dens = sns.kdeplot(
                data=perturbation_score,
                x="pvec",
                hue=pert_key,
                fill=False,
                common_norm=False,
                ax=axis,
            )
            density_maxima = []
            for line in plot_dens.get_lines():
                density = np.asarray(line.get_ydata(), dtype=float)
                if density.size:
                    density_maxima.append(float(np.nanmax(density)))
            top_r = max(density_maxima, default=1.0)
            plt.close(probe)
            perturbation_score["y_jitter"] = perturbation_score["pvec"]
            rng = np.random.default_rng()
            gd2 = next(
                iter(
                    set(perturbation_score["mix"]).difference(
                        [
                            f"{target_gene} {non_perturbed_label}",
                            f"{target_gene} {perturbation_type}",
                        ]
                    )
                )
            )
            perturbation_score.loc[perturbation_score["mix"] == gd2, "y_jitter"] = (
                rng.uniform(
                    low=0.001,
                    high=top_r / 10,
                    size=sum(perturbation_score["mix"] == gd2),
                ).astype(np.float32)
            )
            perturbation_score.loc[
                perturbation_score["mix"] == f"{target_gene} {perturbation_type}",
                "y_jitter",
            ] = rng.uniform(
                low=-top_r / 10,
                high=0,
                size=sum(
                    perturbation_score["mix"] == f"{target_gene} {perturbation_type}"
                ),
            )
            perturbation_score.loc[
                perturbation_score["mix"] == f"{target_gene} {non_perturbed_label}",
                "y_jitter",
            ] = rng.uniform(
                low=-top_r / 10,
                high=0,
                size=sum(
                    perturbation_score["mix"] == f"{target_gene} {non_perturbed_label}"
                ),
            )
            # If split_by is provided, split densities based on the split_by
            if split_by is not None:
                sns.set_theme(style="whitegrid")
                g = sns.FacetGrid(
                    data=perturbation_score,
                    col=split_by,
                    hue="mix",
                    palette=palette,
                    height=5,
                    sharey=False,
                )
                g.map(sns.kdeplot, "pvec", fill=True, common_norm=False, alpha=0.7)
                g.map(sns.scatterplot, "pvec", "y_jitter", s=10, alpha=0.5)
                g.set_axis_labels("Perturbation score", "Cell density")
                g.add_legend(title="mix", fontsize=14, title_fontsize=16)
                g.despine(left=True)

            # If split_by is not provided, create a single plot
            else:
                sns.set_theme(style="whitegrid")
                plt.figure()
                sns.kdeplot(
                    data=perturbation_score,
                    x="pvec",
                    hue="mix",
                    fill=True,
                    common_norm=False,
                    palette=palette,
                    alpha=0.7,
                )
                sns.scatterplot(
                    data=perturbation_score,
                    x="pvec",
                    y="y_jitter",
                    hue="mix",
                    palette=palette,
                    s=10,
                    alpha=0.5,
                )
                plt.xlabel("Perturbation score", fontsize=16)
                plt.ylabel("Cell density", fontsize=16)
                plt.title("Density", fontsize=18)
                plt.legend(title="mixscape class", title_fontsize=14, fontsize=12)
                sns.despine()

        if return_fig:
            return plt.gcf()
        plt.show()

        return None

    def plot_violin(  # pragma: no cover
        self,
        adata: AnnData,
        target_gene_idents: str | list[str],
        *,
        keys: str | Sequence[str] = "mixscape_class_p_ko",
        groupby: str | None = "mixscape_class",
        log: bool = False,
        use_raw: bool | None = None,
        stripplot: bool = True,
        hue: str | None = None,
        jitter: float | bool = True,
        size: int = 1,
        layer: str | None = None,
        scale: Literal["area", "count", "width"] = "width",
        order: Sequence[str] | None = None,
        multi_panel: bool | None = None,
        xlabel: str = "",
        ylabel: str | Sequence[str | None] | None = None,
        rotation: float | None = None,
        ax: Axes | None = None,
        return_fig: bool = False,
        **kwargs,
    ) -> Axes | Figure | FacetGrid | list[Axes] | None:
        """Violin plot using mixscape results.

        Requires `Mixscape.mixscape` to be run first.

        Args:
            adata: The annotated data object.
            target_gene_idents: Target gene name to plot.
            keys: Keys for accessing variables of `.var_names` or fields of `.obs`. Default is 'mixscape_class_p_ko'.
            groupby: The key of the observation grouping to consider. Default is 'mixscape_class'.
            log: Plot on logarithmic axis.
            use_raw: Whether to use `raw` attribute of `adata`.
            stripplot: Add a stripplot on top of the violin plot.
            order: Order in which to show the categories.
            xlabel: Label of the x-axis. Defaults to `groupby` if `rotation` is `None`, otherwise, no label is shown.
            ylabel: Label of the y-axis. If `None` and `groupby` is `None`, defaults to `'value'`.
                    If `None` and `groupby` is not `None`, defaults to `keys`.
            ax: A matplotlib axes object. Only works if plotting a single component.
            **kwargs: Additional arguments to `seaborn.violinplot`.

        Returns:
            If `return_fig` is `True`, returns the figure (as Axes list if it's a multi-panel plot), otherwise `None`.

        """
        if groupby is None and hue is not None:
            raise ValueError("Violin hue requires an observation grouping column")
        selected = (
            [target_gene_idents]
            if isinstance(target_gene_idents, str)
            else target_gene_idents
        )
        labels = adata.obs[groupby or "mixscape_class"]
        adata = adata[labels.isin(selected)]

        sanitize_anndata(adata)
        use_raw = check_use_raw(adata, use_raw)
        if isinstance(keys, str):
            keys = [keys]
        keys = list(
            OrderedDict.fromkeys(keys)
        )  # remove duplicates, preserving the order

        if isinstance(ylabel, str | type(None)):
            ylabel = [ylabel] * (1 if groupby is None else len(keys))
        if groupby is None:
            if len(ylabel) != 1:
                raise ValueError(
                    f"Expected number of y-labels to be `1`, found `{len(ylabel)}`."
                )
        elif len(ylabel) != len(keys):
            raise ValueError(
                f"Expected number of y-labels to be `{len(keys)}`, found `{len(ylabel)}`."
            )

        if groupby is not None:
            if hue is not None:
                obs_df = get.obs_df(
                    adata, keys=[groupby] + keys + [hue], layer=layer, use_raw=use_raw
                )
            else:
                obs_df = get.obs_df(
                    adata, keys=[groupby] + keys, layer=layer, use_raw=use_raw
                )

        else:
            obs_df = get.obs_df(adata, keys=keys, layer=layer, use_raw=use_raw)
        if groupby is None:
            obs_tidy = pd.melt(obs_df, value_vars=keys)
            x = "variable"
            ys = ["value"]
        else:
            obs_tidy = obs_df
            x = groupby
            ys = keys

        if multi_panel and groupby is None and len(ys) == 1:
            # This is a quick and dirty way for adapting scales across several keys if groupby is None.
            y = ys[0]

            kwargs.setdefault("legend", False)
            g = sns.catplot(
                y=y,
                data=obs_tidy,
                kind="violin",
                density_norm=scale,
                col=x,
                col_order=keys,
                sharey=False,
                order=keys,
                cut=0,
                inner=None,
                **kwargs,
            )

            if stripplot:
                grouped_df = obs_tidy.groupby(x)
                for ax_id, key in zip(range(g.axes.shape[1]), keys, strict=False):
                    sns.stripplot(
                        y=y,
                        data=grouped_df.get_group(key),
                        jitter=jitter,
                        size=size,
                        color="black",
                        ax=g.axes[0, ax_id],
                    )
            if log:
                g.set(yscale="log")
            g.set_titles(col_template="{col_name}").set_xlabels("")
            if rotation is not None:
                for ax in g.axes[0]:  # noqa: PLR1704
                    ax.tick_params(axis="x", labelrotation=rotation)
        else:
            # set by default the violin plot cut=0 to limit the extend
            # of the violin plot (see stacked_violin code) for more info.
            kwargs.setdefault("cut", 0)
            kwargs.setdefault("inner")

            if ax is None:
                axs, _, _, _ = _utils.setup_axes(
                    ax=ax,
                    panels=["x"] if groupby is None else keys,
                    show_ticks=True,
                    right_margin=0.3,
                )
            else:
                axs = [ax]
            for ax, y, ylab in zip(axs, ys, ylabel, strict=False):
                ax = sns.violinplot(
                    x=x,
                    y=y,
                    data=obs_tidy,
                    order=order,
                    orient="vertical",  # type: ignore[arg-type]
                    density_norm=scale,
                    ax=ax,
                    hue=hue,
                    **kwargs,
                )
                # Get the handles and labels.
                handles, labels = ax.get_legend_handles_labels()
                if stripplot:
                    ax = sns.stripplot(
                        x=x,
                        y=y,
                        data=obs_tidy,
                        order=order,
                        jitter=jitter,
                        palette="dark:black",
                        size=size,
                        ax=ax,
                        hue=hue,
                        dodge=True,
                    )
                if xlabel == "" and groupby is not None and rotation is None:
                    xlabel = groupby.replace("_", " ")
                ax.set_xlabel(xlabel)
                if ylab is not None:
                    ax.set_ylabel(ylab)

                if log:
                    ax.set_yscale("log")
                if rotation is not None:
                    ax.tick_params(axis="x", labelrotation=rotation)

        if hue is not None and stripplot is True:
            plt.legend(handles, labels)

        if return_fig:
            if multi_panel and groupby is None and len(ys) == 1:
                return g
            elif len(axs) == 1:
                return axs[0]
            else:
                return axs
        plt.show()
        return None

    def plot_lda(  # pragma: no cover
        self,
        adata: AnnData,
        control: str,
        *,
        mixscape_class: str = "mixscape_class",
        mixscape_class_global: str = "mixscape_class_global",
        perturbation_type: str | None = "KO",
        lda_key: str = "mixscape_lda",
        n_components: int | None = None,
        color_map: Colormap | str | None = None,
        palette: str | Sequence[str] | None = None,
        ax: Axes | None = None,
        return_fig: bool = False,
        **kwds,
    ) -> Figure | None:
        """Visualizing perturbation responses with Linear Discriminant Analysis. Requires `Mixscape.mixscape()` to be run first.

        Args:
            adata: The annotated data object.
            control: Control category from the `pert_key` column.
            mixscape_class: The column of `.obs` with the mixscape classification result.
            mixscape_class_global: The column of `.obs` with mixscape global classification result (perturbed, NP or NT).
            perturbation_type: Specify type of CRISPR perturbation expected for labeling mixscape classifications.
            n_components: The number of dimensions of the embedding.
            lda_key: If not specified, lda looks .uns["mixscape_lda"] for the LDA results.
            color_map: Matplotlib color map.
            palette: Matplotlib palette.
            ax: Matplotlib axes.
            **kwds: Additional arguments to `scanpy.pl.umap`.

        """
        if mixscape_class not in adata.obs:
            raise ValueError(
                f'Did not find `.obs["{mixscape_class!r}"]`. Please run the `mixscape` function first.'
            )
        if lda_key not in adata.uns:
            raise ValueError(
                f'Did not find `.uns["{lda_key!r}"]`. Please run the `lda` function first.'
            )

        adata_subset = adata[
            (adata.obs[mixscape_class_global] == perturbation_type)
            | (adata.obs[mixscape_class] == control)
        ].copy()
        adata_subset.obsm[lda_key] = adata_subset.uns[lda_key]
        if n_components is None:
            n_components = adata_subset.uns[lda_key].shape[1]
        sc.pp.neighbors(adata_subset, use_rep=lda_key)
        sc.tl.umap(adata_subset, n_components=n_components)
        fig = sc.pl.legacy.umap(
            adata_subset,
            color=mixscape_class,
            palette=palette,
            color_map=color_map,
            return_fig=return_fig,
            show=False,
            ax=ax,
            **kwds,
        )

        if return_fig:
            return fig  # type: ignore[return-value]
        plt.show()
        return None
