"""Reproduce the observed-cell data analysis in the Norman tutorial."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from alphadiana.analysis.mixscape import Mixscape
from alphadiana.analysis.perturbation_spaces import transfer_observed_labels

if TYPE_CHECKING:
    from anndata import AnnData
    from matplotlib.figure import Figure

# Observed study labels from the pertpy Norman tutorial. MIT, see third_party/pertpy-LICENSE.txt.
_S_GENES = [
    "MCM5",
    "PCNA",
    "TYMS",
    "FEN1",
    "MCM2",
    "MCM4",
    "RRM1",
    "UNG",
    "GINS2",
    "MCM6",
    "CDCA7",
    "DTL",
    "PRIM1",
    "UHRF1",
    "HELLS",
    "RFC2",
    "RPA2",
    "NASP",
    "RAD51AP1",
    "GMNN",
    "WDR76",
    "SLBP",
    "CCNE2",
    "UBR7",
    "POLD3",
    "MSH2",
    "ATAD2",
    "RAD51",
    "RRM2",
    "CDC45",
    "CDC6",
    "EXO1",
    "TIPIN",
    "DSCC1",
    "BLM",
    "CASP8AP2",
    "USP1",
    "CLSPN",
    "POLA1",
    "CHAF1B",
    "BRIP1",
    "E2F8",
]
_G2M_GENES = [
    "HMGB2",
    "CDK1",
    "NUSAP1",
    "UBE2C",
    "BIRC5",
    "TPX2",
    "TOP2A",
    "NDC80",
    "CKS2",
    "NUF2",
    "CKS1B",
    "MKI67",
    "TMPO",
    "CENPF",
    "TACC3",
    "FAM64A",
    "SMC4",
    "CCNB2",
    "CKAP2L",
    "CKAP2",
    "AURKB",
    "BUB1",
    "KIF11",
    "ANP32E",
    "TUBB4B",
    "GTSE1",
    "KIF20B",
    "HJURP",
    "CDCA3",
    "HN1",
    "CDC20",
    "TTK",
    "CDC25C",
    "KIF2C",
    "RANGAP1",
    "NCAPD2",
    "DLGAP5",
    "CDCA2",
    "CDCA8",
    "ECT2",
    "KIF23",
    "HMMR",
    "AURKA",
    "PSRC1",
    "ANLN",
    "LBR",
    "CKAP5",
    "CENPE",
    "CTCF",
    "NEK2",
    "G2E3",
    "GAS2L3",
    "CBX5",
    "CENPA",
]
_PROGRAMMES = {
    "G1 cell cycle": [
        "CDKN1A",
        {"CDKN1B", "CDKN1A"},
        "CDKN1B",
        {"CDKN1C", "CDKN1A"},
        {"CDKN1C", "CDKN1B"},
        "CDKN1C",
    ],
    "Erythroid": [
        {"CNN1", "CBL"},
        {"PTPN12", "CBL"},
        {"PTPN9", "CBL"},
        {"UBASH3B", "CBL"},
        {"SAMD1", "PTPN12"},
        {"SAMD1", "UBASH3B"},
        {"UBASH3B", "CNN1"},
        {"UBASH3B", "PTPN12"},
        {"UBASH3B", "PTPN9"},
        {"UBASH3B", "UBASH3A"},
        {"ZBTB25", "UBASH3B"},
        {"SAMD1", "BPGM"},
        "PTPN1",
        {"PTPN12", "PTPN9"},
        {"PTPN12", "UBASH3A"},
        {"ZBTB25", "PTPN12"},
        {"CNN1", "UBASH3A"},
    ],
    "Pioneer factors": [
        {"FOXF1", "FOXA1"},
        {"FOXL2", "FOXA1"},
        {"FOXA1", "HOXB9"},
        {"FOXA3", "FOXA1"},
        {"FOXA3", "FOXF1"},
        {"FOXA3", "FOXL2"},
        {"FOXA3", "HOXB9"},
        "FOXA3",
        {"FOXL2", "FOXF1"},
        {"FOXF1", "HOXB9"},
        {"MEIS1", "FOXL2"},
        "HOXA13",
        "HOXC13",
        {"POU3F2", "FOXL2"},
        "TP73",
        "MIDN",
        {"IER5L", "LYL1"},
        "HOXC13",
        {"SNAI1", "DUSP9"},
        {"SNAI1", "ZBTB10"},
    ],
    "Granulocyte apoptosis": [
        "SPI1",
        "CEBPA",
        {"CEBPA", "CEBPB"},
        "CEBPB",
        {"CEBPE", "CEBPA"},
        {"CEBPE", "CEBPB"},
        {"CEBPE", "RUNX1T1"},
        {"CEBPE", "SPI1"},
        "CEBPE",
        {"CEBPE", "ETS2"},
        {"KLF1", "CEBPA"},
        {"FOSB", "CEBPB"},
        {"CEBPE", "FOSB"},
        {"CEBPA", "ZC3HAV1"},
        {"CEBPA", "JUN"},
    ],
    "Pro-growth": [
        {"CEBPE", "KLF1"},
        "KLF1",
        {"KLF1", "BAK1"},
        {"KLF1", "MAP2K6"},
        {"KLF1", "TGFBR2"},
        "ELMSAN1",
        {"SLC38A2", "MAP2K3"},
        {"ELMSAN1", "MAP2K3"},
        "MAP2K3",
        {"MAP2K6", "MAP2K3"},
        {"MAP2K6", "ELMSAN1"},
        "MAP2K6",
        {"KLF1", "MAP2K6"},
    ],
    "Megakaryocyte": [
        {"MAPK1", "TGFBR2"},
        "MAPK1",
        {"MAPK1", "ETS2"},
        "ETS2",
        {"MAPK1", "CEBPB"},
    ],
}


def prepare_norman_cells(cells: AnnData) -> AnnData:
    """Annotate cell cycle and compute the tutorial expression representation."""
    import scanpy as sc

    data = cells.copy()
    data.obs["perturbed"] = np.where(
        data.obs["perturbation_name"] == "control", "control", "perturbed"
    )
    sc.tl.score_genes_cell_cycle(data, s_genes=_S_GENES, g2m_genes=_G2M_GENES)
    sc.pp.normalize_total(data)
    sc.pp.log1p(data)
    sc.pp.highly_variable_genes(data, subset=True, n_top_genes=4000)
    sc.pp.neighbors(data)
    sc.pp.pca(data)
    sc.tl.umap(data)
    return data


def score_norman_cells(
    data: AnnData,
    *,
    random_state: int | None = None,
    n_jobs: int | None = None,
) -> AnnData:
    """Add observed Mixscape classes to data and return the signature-space embedding."""
    import scanpy as sc

    model = Mixscape()
    model.perturbation_signature(
        data,
        pert_key="perturbation_name",
        control="control",
        random_state=random_state,
        n_jobs=n_jobs,
    )
    signatures = data.copy()
    signatures.X = signatures.layers["X_pert"]
    sc.pp.pca(signatures)
    sc.pp.neighbors(signatures, metric="cosine")
    sc.tl.umap(signatures)
    data.obs["guide_ids"] = data.obs["guide_ids"].cat.rename_categories({"": "control"})
    model.mixscape(data, pert_key="guide_ids", control="control", layer="X_pert")
    labels = data.obs["perturbed"].mask(
        data.obs["mixscape_class_global"].eq("NP"), "control"
    )
    data.obs["perturbed_cleaned"] = labels.astype("category")
    return signatures


def norman_silhouettes(data: AnnData, signatures: AnnData) -> pd.Series:
    """Return full-data silhouettes before and after retrospective classification."""
    from sklearn.metrics import silhouette_score

    if not data.obs_names.equals(signatures.obs_names):
        raise ValueError(
            "Original and signature-space observations must have the same order"
        )
    return pd.Series(
        {
            "before": silhouette_score(data.obsm["X_umap"], data.obs["perturbed"]),
            "after": silhouette_score(
                signatures.obsm["X_umap"], data.obs["perturbed_cleaned"]
            ),
        }
    )


def annotate_norman_programmes(data: AnnData) -> None:
    """Map measured labels to the study's reported gene programmes."""
    programmes = {}
    for programme, observed in _PROGRAMMES.items():
        for label in observed:
            key = label if isinstance(label, str) else frozenset(label)
            programmes.setdefault(key, set()).add(programme)
    programmes["control"] = {"Control"}
    labels = data.obs["perturbation_name"]
    annotation = {}
    for name in labels.dropna().unique():
        matches = programmes.get(name, set()) | programmes.get(
            frozenset(name.split("+")), set()
        )
        if len(matches) > 1:
            raise ValueError(
                f"Observed label {name!r} has multiple programmes: {sorted(matches)}"
            )
        annotation[name] = next(iter(matches), "Unknown")
    data.obs["gene_programme"] = labels.map(annotation).astype("category")


def norman_classifier_embedding(data: AnnData) -> AnnData:
    """Summarize the retained observed groups and compute their two-dimensional UMAP."""
    import scanpy as sc

    from alphadiana.analysis.mlp_classifier_space import mlp_classifier_space

    annotated = data[data.obs["mixscape_class_global"].ne("NP")]
    profiles = mlp_classifier_space(
        annotated,
        target_col="perturbation_name",
        hidden_dim=[512, 256],
        dropout=0.05,
        batch_size=64,
        batch_norm=True,
        max_epochs=5,
    )
    sc.pp.neighbors(profiles, use_rep="X", n_neighbors=10)
    sc.tl.umap(profiles)
    return profiles


def transfer_norman_programmes(
    profiles: AnnData, *, keep_unresolved: bool = True
) -> None:
    """Fill the Unknown labels from observed neighbors and retain their uncertainty."""
    transfer_observed_labels(
        profiles,
        target_column="gene_programme",
        target_val="Unknown",
        keep_unresolved=keep_unresolved,
    )


def plot_norman_classes(data: AnnData) -> Figure:
    """Plot the observed counts by global Mixscape class."""
    from matplotlib import pyplot as plt

    figure, axis = plt.subplots()
    data.obs["mixscape_class_global"].value_counts().plot(kind="bar", ax=axis)
    axis.set(xlabel="Mixscape Classification", ylabel="Cell Count")
    return figure
