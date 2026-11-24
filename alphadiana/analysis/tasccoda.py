"""Prepare a cell lineage and fit tree-aggregated compositional abundance."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Literal

import numpy as np
import pandas as pd

from alphadiana.analysis.cell_type_composition import (
    _check_composition_axes,
    _effect_key,
    _expected_samples,
    _prepare_composition,
)

if TYPE_CHECKING:
    from anndata import AnnData
    from ete4 import Tree
    from toytree import ToyTree
    from xarray import DataTree

# Adapted from pertpy 9829c1a2. MIT, see third_party/pertpy-LICENSE.txt.


def tasccoda_tree_from_lineage(
    frame: pd.DataFrame, levels: Sequence[str], *, add_level_name: bool = True
) -> Tree:
    """Build a tree from sample annotations or repeated cell-level lineages."""
    from ete4 import Tree

    if isinstance(levels, str) or len(levels) == 0 or len(set(levels)) != len(levels):
        raise ValueError("Provide distinct lineage columns from root to leaf")
    if frame.index.name in levels and frame.index.name not in frame:
        frame = frame.reset_index()
    lineage = frame.loc[:, list(levels)]
    if lineage.isna().any(axis=None):
        raise ValueError("Lineage levels cannot contain missing labels")
    tree = Tree()

    def add_children(parent, branches, depth):
        level = levels[depth]
        is_internal = depth + 1 < len(levels)
        for label in branches[level].unique():
            name = f"{level}_{label}" if add_level_name and is_internal else str(label)
            child = parent.add_child(name=name)
            if is_internal:
                add_children(child, branches[branches[level] == label], depth + 1)

    add_children(tree, lineage, 0)
    return tree


def tasccoda_tree_from_dendrogram(dendrogram: Mapping) -> Tree:
    """Convert saved Scanpy linkage and categories into a named ETE tree."""
    from ete4 import Tree
    from scipy.cluster.hierarchy import to_tree

    linkage = np.asarray(dendrogram["linkage"], dtype=float)
    labels = dendrogram["categories_ordered"]
    if len(labels) != len(linkage) + 1:
        raise ValueError("Expected one category per dendrogram leaf")
    if "categories_idx_ordered" in dendrogram:
        display_order = np.asarray(dendrogram["categories_idx_ordered"])
        if not np.array_equal(np.sort(display_order), np.arange(len(labels))):
            raise ValueError("Dendrogram display order must permute the leaf indices")
        # Linkage references the original categories, while Scanpy saves labels
        # in the dendrogram's display order.
        labels = np.asarray(labels)[np.argsort(display_order)]

    def subtree(node, parent_distance):
        tree = Tree()
        tree.dist = (parent_distance - node.dist) / 2
        if node.is_leaf():
            tree.name = str(labels[node.id])
        else:
            tree.add_child(subtree(node.right, node.dist))
            tree.add_child(subtree(node.left, node.dist))
        return tree

    root = to_tree(linkage)
    tree = subtree(root, root.dist)
    names = set(tree.leaf_names())
    for i, node in enumerate(n for n in tree.descendants() if not n.is_leaf):
        name = str(i)
        while name in names:
            name = f"node_{name}"
        node.name = name
        names.add(name)
    return tree


def _collapse_lineage(tree: Tree) -> None:
    for node in tree.descendants():
        if len(node.children) == 1:
            node.delete()


def prepare_tasccoda(
    counts: AnnData,
    *,
    formula: str,
    lineage_levels: Sequence[str] | None = None,
    tree: str | Tree | ToyTree | None = None,
    add_level_name: bool = True,
    reference_cell_type: str = "automatic",
    automatic_reference_absence_threshold: float = 0.05,
    lambda_0: float = 50,
    lambda_1: float = 5,
    phi: float = 0,
    theta: float = 0.5,
    node_leaves: Sequence[float] | None = None,
) -> AnnData:
    """Prepare sample counts with either ordered lineage columns in var or a named tree.

    The lineage must contain a leaf for every cell type in the count matrix.
    An index name may serve as the last lineage column.
    The tree argument accepts named Newick, an ETE tree, or a legacy ToyTree. Override the
    computed leaf counts with node_leaves in non-reference node order.
    """
    from ete4 import Tree
    from ete4.parser.newick import make_parser

    if (lineage_levels is None) == (tree is None):
        raise ValueError("Provide exactly one of lineage_levels and tree")
    if not np.isfinite([lambda_0, lambda_1, phi, theta]).all():
        raise ValueError("Tree penalties must be finite")
    if not (lambda_0 > lambda_1 > 0 and 0 < theta < 1):
        raise ValueError("Expected lambda_0 > lambda_1 > 0 and 0 < theta < 1")
    prepared = _prepare_composition(
        counts,
        formula=formula,
        reference_cell_type=reference_cell_type,
        automatic_reference_absence_threshold=automatic_reference_absence_threshold,
    )
    if lineage_levels is not None:
        phylogeny = tasccoda_tree_from_lineage(
            prepared.var, lineage_levels, add_level_name=add_level_name
        )
    elif isinstance(tree, str):
        phylogeny = Tree(tree, parser=1)
    elif isinstance(tree, Tree):
        phylogeny = tree.copy()
    else:
        try:
            from toytree import ToyTree
        except ImportError:
            ToyTree = None
        if ToyTree is None or not isinstance(tree, ToyTree):
            raise TypeError("tree must be named Newick, an ETE tree, or a ToyTree")
        phylogeny = Tree()
        nodes_by_source = {}
        for source in tree.treenode.traverse("preorder"):
            target = (
                phylogeny
                if source.up is None
                else nodes_by_source[source.up].add_child()
            )
            target.name = source.name
            target.dist = source.dist
            nodes_by_source[source] = target

    node_names = [node.name for node in phylogeny.descendants()]
    if any(not name for name in node_names) or len(node_names) != len(set(node_names)):
        raise ValueError("Every non-root tree node must have a unique name")
    if not set(prepared.var_names).issubset(phylogeny.leaf_names()):
        raise ValueError("Tree leaves must include every cell type in the count matrix")
    _collapse_lineage(phylogeny)

    nodes = list(phylogeny.descendants())
    node_names = [node.name for node in nodes]
    positions = {name: idx for idx, name in enumerate(node_names)}
    leaf_sets = [set(node.leaf_names()) for node in nodes]
    ancestor = np.array(
        [
            [leaf in descendants for descendants in leaf_sets]
            for leaf in prepared.var_names
        ],
        dtype=float,
    )
    params = prepared.uns["scCODA_params"]
    reference_node = nodes[positions[params["reference_cell_type"]]]
    references = [
        reference_node.name,
        *(node.name for node in list(reference_node.ancestors())[:-1]),
    ]
    reference_indices = [positions[name] for name in references]
    leaves = np.delete(
        np.array([len(leaf_set) for leaf_set in leaf_sets]), reference_indices
    )
    if node_leaves is not None:
        supplied_leaves = np.asarray(node_leaves, dtype=float)
        if (
            supplied_leaves.shape != leaves.shape
            or not np.isfinite(supplied_leaves).all()
            or (supplied_leaves <= 0).any()
        ):
            raise ValueError("Provide one positive leaf count per non-reference node")
        leaves = supplied_leaves
    scale = 1 / (1 + np.exp(-1 * phi * (leaves / prepared.n_vars - 0.5)))
    scaled = 2 * lambda_1 * scale
    if not ((0 < scaled) & (scaled < lambda_0)).all():
        raise ValueError("Scaled slab penalties must be positive and below lambda_0")
    params.update(
        tree_newick=phylogeny.write(
            parser=make_parser(1, dist="%0.17g"), format_root_node=True
        ),
        model_type="tree_agg",
        select_type="sslasso",
        ancestor_matrix=ancestor,
        T=len(nodes),
        node_names=node_names,
        reference_nodes=references,
        reference_index=reference_indices,
        reference_leaf=reference_indices[0],
        sslasso_pen_args={
            "lambda_0": lambda_0,
            "lambda_1": lambda_1,
            "lambda_1_scaled": scaled,
            "node_leaves": leaves,
            "phi": phi,
            "theta": theta,
        },
    )
    return prepared


def fit_tasccoda(
    prepared: AnnData,
    *,
    algorithm: Literal["NUTS", "HMC"] = "NUTS",
    num_samples: int | None = None,
    num_warmup: int | None = None,
    seed: int | None = None,
    progress_bar: bool = False,
    **kernel_options,
) -> AnnData:
    """Return a fitted copy of the prepared lineage and sample counts."""
    from alphadiana.analysis._coda_engine import fit_composition
    from alphadiana.analysis._tasccoda_model import (
        tasccoda_initial_values,
        tasccoda_model,
    )

    fitted = fit_composition(
        prepared,
        tasccoda_model,
        tasccoda_initial_values,
        model_type="tree_agg",
        algorithm=algorithm,
        num_samples=num_samples,
        num_warmup=num_warmup,
        seed=seed,
        progress_bar=progress_bar,
        kernel_options=kernel_options,
    )
    update_tasccoda_effects(fitted)
    return fitted


def update_tasccoda_effects(
    fitted: AnnData, *, hdi_prob: float | None = None, **summary_options
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Store updated summary intervals using the existing posterior."""
    intercepts, effects, nodes = summarize_tasccoda(
        fitted, hdi_prob=hdi_prob, **summary_options
    )
    params = fitted.uns["scCODA_params"]
    fitted.varm["intercept_df"] = intercepts.copy()
    for covariate in params["covariate_names"]:
        fitted.varm[_effect_key(covariate)] = effects.loc[covariate]
    # AnnData cannot write a DataFrame with a MultiIndex. The saved row order
    # follows covariate_names and node_names, which also label the posterior.
    params["node_df"] = nodes.reset_index()
    return intercepts, effects, nodes


def tasccoda_arviz(
    fitted: AnnData,
    *,
    seed: int | None = None,
    num_prior_samples: int = 500,
    posterior_predictive: bool = True,
) -> DataTree:
    """Read labeled sampler diagnostics and optional predictive groups."""
    from alphadiana.analysis._coda_engine import composition_arviz
    from alphadiana.analysis._tasccoda_model import tasccoda_model

    params = fitted.uns["scCODA_params"]
    if params.get("model_type") != "tree_agg":
        raise ValueError("tasccoda_arviz requires a tascCODA fit")
    _check_composition_axes(fitted)
    free_node_dims = ["covariate", "node_nb"]
    dims = {
        "alpha": ["cell_type"],
        "theta": [],
        "a_0": free_node_dims,
        "b_raw_0": free_node_dims,
        "a_1": free_node_dims,
        "b_raw_1": free_node_dims,
        "b_tilde_0": free_node_dims,
        "b_tilde_1": free_node_dims,
        "b_tilde": ["covariate", "node"],
        "beta": ["covariate", "cell_type"],
        "concentrations": ["obs", "cell_type"],
        "counts": ["obs", "cell_type"],
    }
    node_names = list(params["node_names"])
    refs = set(params["reference_index"])
    coords = {
        "cell_type": fitted.var_names.tolist(),
        "node_nb": [node for i, node in enumerate(node_names) if i not in refs],
        "node": node_names,
        "covariate": params["covariate_names"],
        "obs": fitted.obs_names.tolist(),
    }
    return composition_arviz(
        fitted,
        tasccoda_model,
        dims=dims,
        coords=coords,
        seed=seed,
        num_prior_samples=num_prior_samples,
        posterior_predictive=posterior_predictive,
    )


def _node_thresholds(params: dict) -> np.ndarray:
    penalties = params["sslasso_pen_args"]
    theta = np.median(params["mcmc"]["samples"]["theta"])
    spike = penalties["lambda_0"]
    slab = penalties["lambda_1_scaled"]
    probability = (theta * slab / 2) / ((theta * slab / 2) + ((1 - theta) * spike / 2))
    threshold = 1 / (spike - slab) * np.log(1 / probability - 1)
    references = np.sort(params["reference_index"])
    return np.insert(threshold, references - np.arange(len(references)), 0)


def summarize_tasccoda(
    fitted: AnnData, *, hdi_prob: float | None = None, **summary_options
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Return intercepts, cell-type effects and lineage-node effects."""
    import arviz as az

    posterior = tasccoda_arviz(fitted, num_prior_samples=0, posterior_predictive=False)
    options = dict(summary_options)
    if hdi_prob is not None:
        options.update(ci_prob=hdi_prob, ci_kind="hdi")
    var_names = ["alpha", "b_tilde", "beta"]
    summary = pd.DataFrame(
        az.summary(data=posterior, var_names=var_names, kind="stats", **options)
    )
    summary["Median"] = np.concatenate(
        [
            posterior["posterior"][var].median(dim=["chain", "draw"]).values.ravel()
            for var in var_names
        ]
    )

    params = fitted.uns["scCODA_params"]
    covariates = params["covariate_names"]
    node_names = params["node_names"]
    cell_types = fitted.var_names
    node_end = fitted.n_vars + len(node_names) * len(covariates)
    intercepts = summary.iloc[: fitted.n_vars].copy()
    nodes = summary.iloc[fitted.n_vars : node_end].copy()
    effects = summary.iloc[node_end:].copy()
    intercepts.index = pd.Index(cell_types, name="Cell Type")
    nodes.index = pd.MultiIndex.from_product(
        [[name + "_node" for name in covariates], node_names],
        names=["Covariate", "Node"],
    )
    effects.index = pd.MultiIndex.from_product(
        [covariates, cell_types], names=["Covariate", "Cell Type"]
    )

    nodes["Delta"] = np.tile(_node_thresholds(params), len(covariates))
    nodes["Is credible"] = nodes["Median"].abs() > nodes["Delta"]
    nodes["Final Parameter"] = np.where(nodes["Is credible"], nodes["Median"], 0)
    effects["Effect"] = np.matmul(
        np.kron(np.eye(len(covariates), dtype=int), params["ancestor_matrix"]),
        nodes["Final Parameter"].to_numpy(),
    )
    intercepts["Final Parameter"] = intercepts["mean"]
    baseline, by_covariate, log_fold = _expected_samples(
        fitted, intercepts["mean"].to_numpy(dtype=float), effects["Effect"].to_numpy()
    )
    intercepts["Expected Sample"] = baseline
    effects["Expected Sample"] = by_covariate
    effects["log2-fold change"] = log_fold

    intervals = [name for name in summary if re.search("hdi|eti", name)]
    columns = {
        "sd": "SD",
        **{
            name: re.sub(
                r"(hdi|eti)(\d+)_(lb|ub)",
                lambda m: (
                    f"{m[1].upper()} {m[2]}% {'lower' if m[3] == 'lb' else 'upper'}"
                ),
                name,
            )
            for name in intervals
        },
    }
    return (
        intercepts[["Final Parameter", *intervals, "sd", "Expected Sample"]].rename(
            columns=columns
        ),
        effects[
            [
                "Effect",
                "Median",
                *intervals,
                "sd",
                "Expected Sample",
                "log2-fold change",
            ]
        ].rename(columns=columns),
        nodes[
            ["Final Parameter", "Median", *intervals, "sd", "Delta", "Is credible"]
        ].rename(columns=columns),
    )


def credible_tasccoda_effects(fitted: AnnData) -> pd.Series:
    """Return the saved node credibility decisions for every covariate."""
    params = fitted.uns["scCODA_params"]
    if params.get("model_type") != "tree_agg" or "node_df" not in params:
        raise ValueError("Run fit_tasccoda before reading credible effects")
    _check_composition_axes(fitted)
    return params["node_df"].set_index(["Covariate", "Node"])["Final Parameter"] != 0
