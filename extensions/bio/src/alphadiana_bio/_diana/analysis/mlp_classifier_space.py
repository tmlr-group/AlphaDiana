"""Train an MLP and aggregate the hidden activations of observed cells."""

# Training and sampling follow pertpy 9829c1a2 under the MIT license.
# See third_party/pertpy-LICENSE.txt.

from __future__ import annotations

from typing import Any

import flax.linen as nn
import jax
import jax.numpy as jnp
import numpy as np
import optax
import pandas as pd
from anndata import AnnData
from flax.training import train_state
from jax import random
from scipy.sparse import issparse
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import OneHotEncoder

from alphadiana.analysis._cell_grouping import cell_matrix
from alphadiana.analysis.perturbation_spaces import _profiles, _with_string_labels

_MAX_BLOCK_ELEMENTS = 8_000_000


class MLP(nn.Module):
    """A multilayer perceptron with ReLU activations, optional Dropout and optional BatchNorm."""

    sizes: list[int]
    dropout: float = 0.0
    batch_norm: bool = True
    layer_norm: bool = False
    last_layer_act: str = "linear"

    @nn.compact
    def __call__(self, x: jnp.ndarray, training: bool = True) -> jnp.ndarray:
        for i in range(len(self.sizes) - 1):
            x = nn.Dense(self.sizes[i + 1])(x)

            if i < len(self.sizes) - 2:
                if self.batch_norm:
                    x = nn.BatchNorm(use_running_average=not training)(x)
                elif self.layer_norm:
                    x = nn.LayerNorm()(x)

                x = nn.relu(x)

                if self.dropout > 0 and training:
                    x = nn.Dropout(rate=self.dropout, deterministic=not training)(x)

        if self.last_layer_act == "ReLU":
            x = nn.relu(x)

        return x

    @nn.compact
    def embedding(self, x: jnp.ndarray, training: bool = False) -> jnp.ndarray:
        for i in range(len(self.sizes) - 2):
            x = nn.Dense(self.sizes[i + 1])(x)

            if self.batch_norm:
                x = nn.BatchNorm(use_running_average=True)(x)
            elif self.layer_norm:
                x = nn.LayerNorm()(x)

            x = nn.relu(x)

            if self.dropout > 0 and training:
                x = nn.Dropout(rate=self.dropout, deterministic=True)(x)

        return x


class TrainState(train_state.TrainState):
    batch_stats: Any


def create_train_state(
    rng: jnp.ndarray, model: nn.Module, input_shape: tuple[int, ...], lr: float
) -> TrainState:
    dummy_input = jnp.ones((1,) + input_shape)
    rng, init_rng, dropout_rng = random.split(rng, 3)
    variables = model.init(
        {"params": init_rng, "dropout": dropout_rng}, dummy_input, training=True
    )
    params = variables["params"]
    batch_stats = variables.get("batch_stats", {})

    tx = optax.adamw(learning_rate=lr, weight_decay=0.1)

    return TrainState.create(
        apply_fn=model.apply, params=params, tx=tx, batch_stats=batch_stats
    )


@jax.jit
def train_step(
    state: TrainState, batch: tuple[jnp.ndarray, jnp.ndarray], rng: jnp.ndarray
) -> tuple[TrainState, float]:
    def loss_fn(params):
        x, y = batch
        variables = {"params": params, "batch_stats": state.batch_stats}
        logits, new_batch_stats = state.apply_fn(
            variables, x, training=True, mutable=["batch_stats"], rngs={"dropout": rng}
        )

        y_indices = jnp.argmax(y, axis=1)
        loss = optax.softmax_cross_entropy_with_integer_labels(logits, y_indices).mean()
        return loss, new_batch_stats

    (loss, new_batch_stats), grads = jax.value_and_grad(loss_fn, has_aux=True)(
        state.params
    )
    state = state.apply_gradients(grads=grads)
    state = state.replace(batch_stats=new_batch_stats["batch_stats"])

    return state, loss


@jax.jit
def train_steps(
    state: TrainState, batches: tuple[jnp.ndarray, jnp.ndarray], rngs: jnp.ndarray
) -> TrainState:
    """Apply :func:`train_step` to each of the stacked batches in turn."""

    def step(
        state: TrainState, batch: tuple[jnp.ndarray, jnp.ndarray, jnp.ndarray]
    ) -> tuple[TrainState, None]:
        x, y, rng = batch
        return train_step(state, (x, y), rng)[0], None

    return jax.lax.scan(step, state, (*batches, rngs))[0]


@jax.jit
def val_step(state: TrainState, batch: tuple[jnp.ndarray, jnp.ndarray]) -> float:
    x, y = batch
    variables = {"params": state.params, "batch_stats": state.batch_stats}
    logits = state.apply_fn(variables, x, training=False)

    y_indices = jnp.argmax(y, axis=1)
    loss = optax.softmax_cross_entropy_with_integer_labels(logits, y_indices).mean()
    return loss  # type: ignore[return-value]


@jax.jit
def get_embeddings(state: TrainState, x: jnp.ndarray) -> jnp.ndarray:
    variables = {"params": state.params, "batch_stats": state.batch_stats}
    return state.apply_fn(variables, x, training=False, method="embedding")


class _CellBatches:
    """Keep sparse expression sparse until a batch is needed."""

    def __init__(self, adata: AnnData):
        data = adata.X
        self.data = (
            data.tocsr() if issparse(data) else np.asarray(data, dtype=np.float32)
        )
        self.labels = adata.obsm["encoded_perturbations"]

    def __len__(self) -> int:
        return self.data.shape[0]

    def get_batch(self, indices: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        if issparse(self.data):
            values = self.data[indices.ravel()].toarray().astype(np.float32, copy=False)
            matrix = values.reshape(*indices.shape, self.data.shape[1])
        else:
            matrix = self.data[indices]
        return matrix, self.labels[indices]


def _split_keys(rng: jnp.ndarray, n: int) -> jnp.ndarray:
    """The ``n`` subkeys produced by repeatedly calling ``rng, subkey = random.split(rng)``."""

    def step(carry: jnp.ndarray, _) -> tuple[jnp.ndarray, jnp.ndarray]:
        carry, subkey = random.split(carry)
        return carry, subkey

    return jax.lax.scan(step, rng, length=n)[1]


def create_batched_indices(
    dataset_size: int,
    rng: jnp.ndarray,
    batch_size: int,
    n_batches: int,
    weights: jnp.ndarray | None = None,
) -> np.ndarray:
    """Create batched indices for training, optionally with weighted sampling."""
    if n_batches == 0:
        return np.empty((0, batch_size), dtype=np.int32)

    def draw(batch_rng: jnp.ndarray) -> jnp.ndarray:
        if weights is not None:
            return random.choice(
                batch_rng, dataset_size, shape=(batch_size,), p=weights
            )
        return random.choice(
            batch_rng, dataset_size, shape=(batch_size,), replace=False
        )

    return np.asarray(jax.vmap(draw)(_split_keys(rng, n_batches)))


def mlp_classifier_space(
    adata: AnnData,
    *,
    target_col: str = "perturbation",
    layer_key: str | None = None,
    embedding_key: str | None = None,
    hidden_dim: list[int] | None = None,
    dropout: float = 0.0,
    batch_norm: bool = True,
    batch_size: int = 128,
    test_split_size: float = 0.2,
    validation_split_size: float = 0.25,
    max_epochs: int = 20,
    val_epochs_check: int = 2,
    patience: int = 2,
    lr: float = 1e-4,
    seed: int = 42,
    balance_classes: bool = False,
) -> AnnData:
    """Fit the seeded classifier and return one averaged embedding per observed label."""
    if batch_size < 1 or max_epochs < 1 or val_epochs_check < 1 or patience < 1:
        raise ValueError(
            "Batch size, training epochs, validation interval and patience must be positive"
        )
    if hidden_dim is None:
        hidden_dim = [512]

    obs = adata.obs
    labels = obs[target_col]
    if labels.isna().any() or labels.nunique() < 2:
        raise ValueError(
            f"obs[{target_col!r}] must contain two or more labels with no missing values"
        )
    grouped_obs = _with_string_labels(obs, target_col)
    matrix = cell_matrix(
        adata, obsm_key=embedding_key, layer_key=layer_key, default_x=True
    )
    adata = AnnData(X=matrix, obs=obs.copy())

    # Labels are strings, one hot encoding for classification
    n_classes = len(adata.obs[target_col].unique())
    labels = adata.obs[target_col].to_numpy().reshape(-1, 1)
    encoder = OneHotEncoder()
    encoded_labels = encoder.fit_transform(labels).toarray()
    adata.obsm["encoded_perturbations"] = encoded_labels.astype(np.float32)

    X = list(range(adata.n_obs))
    y = adata.obs[target_col]

    X_train, _, y_train, _ = train_test_split(
        X, y, test_size=test_split_size, stratify=y, random_state=seed
    )
    X_train, X_val, _, _ = train_test_split(
        X_train,
        y_train,
        test_size=validation_split_size,
        stratify=y_train,
        random_state=seed,
    )

    if len(X_train) < batch_size:
        raise ValueError(
            "Training split has fewer cells than a full batch. Reduce batch_size."
        )
    train_dataset = _CellBatches(adata[X_train])
    val_dataset = _CellBatches(adata[X_val])
    total_dataset = _CellBatches(adata)

    rng = random.PRNGKey(seed)
    rng, init_rng, train_rng = random.split(rng, 3)

    sizes = [adata.n_vars] + hidden_dim + [n_classes]
    model = MLP(sizes=sizes, dropout=dropout, batch_norm=batch_norm)

    state = create_train_state(init_rng, model, (adata.n_vars,), lr)

    # Create weighted sampling for class imbalance
    labels = jnp.asarray(train_dataset.labels)
    weights = (
        1.0 / (labels @ jnp.sum(labels, axis=0))
        if balance_classes
        else jnp.ones(len(labels))
    )
    weights = weights / jnp.sum(weights)

    n_batches_per_epoch = len(train_dataset) // batch_size
    n_steps = max_epochs * n_batches_per_epoch
    train_batches = create_batched_indices(
        len(train_dataset), train_rng, batch_size, n_steps, weights
    )
    step_rngs = np.asarray(_split_keys(rng, n_steps))

    best_val_loss: float | jax.Array = float("inf")
    patience_counter = 0

    step_elements = batch_size * (adata.n_vars + n_classes)
    steps_per_chunk = max(
        1, min(n_batches_per_epoch, _MAX_BLOCK_ELEMENTS // step_elements)
    )

    for epoch in range(max_epochs):
        epoch_end = (epoch + 1) * n_batches_per_epoch
        for start in range(epoch * n_batches_per_epoch, epoch_end, steps_per_chunk):
            steps = slice(start, min(start + steps_per_chunk, epoch_end))
            batch_data, batch_labels = train_dataset.get_batch(train_batches[steps])
            state = train_steps(state, (batch_data, batch_labels), step_rngs[steps])

        if (epoch + 1) % val_epochs_check == 0:
            val_losses = []
            for i in range(0, len(val_dataset), batch_size):
                val_indices = np.arange(i, min(i + batch_size, len(val_dataset)))
                val_batch_data, val_batch_labels = val_dataset.get_batch(val_indices)
                val_loss = val_step(state, (val_batch_data, val_batch_labels))
                val_losses.append(val_loss)

            avg_val_loss = jnp.mean(jnp.array(val_losses))

            if avg_val_loss < best_val_loss:
                best_val_loss = avg_val_loss
                patience_counter = 0
            else:
                patience_counter += 1

            if patience_counter >= patience:
                break

    # Extract embeddings
    embeddings_list = []
    for i in range(0, len(total_dataset), batch_size * 2):
        indices = np.arange(i, min(i + batch_size * 2, len(total_dataset)))
        batch_data, _ = total_dataset.get_batch(indices)
        embeddings_list.append(get_embeddings(state, batch_data))

    all_embeddings = np.asarray(jnp.concatenate(embeddings_list, axis=0))

    # Average the per-cell embeddings within each perturbation to obtain one embedding per perturbation.
    cell_embeddings = pd.DataFrame(all_embeddings)
    cell_embeddings[target_col] = grouped_obs[target_col].to_numpy()
    aggregated = cell_embeddings.groupby(target_col, observed=True).mean()

    return _profiles(
        grouped_obs,
        target_col,
        aggregated.index,
        aggregated.to_numpy(dtype=np.float32, copy=True),
    )
