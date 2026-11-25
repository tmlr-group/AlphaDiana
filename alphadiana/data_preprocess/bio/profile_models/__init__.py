"""Shared model specification, protocol, and train-only loader for bio_profile_pred.

Intentionally imports no scGen, CPA, scvi-tools, or PyTorch dependencies.
"""

from .loader import (
    default_state_gene_axis,
    load_train_only_h5ad,
    select_train_only_cells,
)
from .protocol import ProfilePredictor, TrainMeanDummyPredictor, TrainOnlyProfileData
from .spec import ProfileModelSpec, load_profile_model_spec, save_profile_model_spec

__all__ = [
    "ProfileModelSpec",
    "ProfilePredictor",
    "TrainMeanDummyPredictor",
    "TrainOnlyProfileData",
    "default_state_gene_axis",
    "load_profile_model_spec",
    "load_train_only_h5ad",
    "save_profile_model_spec",
    "select_train_only_cells",
]
