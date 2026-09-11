"""Every deep architecture, and THE SHAPE OF DATA EACH ONE IS FOR.

WHY A CATALOGUE AND NOT A LIST OF NAMES
---------------------------------------
"autoencoders, encoders, neural networks, CNNs, RNN, transformers" is a list of
names, and a list of names is unusable: nothing in it says which entries may be
pointed at a CSV of unordered customer rows. The answer differs per entry, and
getting it wrong is silent. An LSTM fitted on rows with no clock is the single
most common deep-learning mistake made on tabular data -- the recurrence is
real, the loss goes down, a number comes out, and the number describes the
file's SORT ORDER. Nothing about the fit looks wrong.

So every entry here DECLARES the shape of data it is for, and
:func:`deep.train_deep` refuses a mismatch (against ``dataset_nature``'s
verdict, which is the one detector that answers "are these rows ordered")
instead of fitting it.

WHAT THIS MODULE DOES NOT DO. It does not train, split, score, or touch a file.
It builds ``nn.Module``s and states facts about them; ``deep.py`` owns the data,
the split, the loss, the bounds and the contract. A module that both describes
an architecture and evaluates it is two answers to "was this any good".

NO PRETRAINED WEIGHTS, NO ``transformers`` PACKAGE. The transformer here is
``torch.nn.TransformerEncoder`` with randomly initialised weights and a few
thousand parameters, fitted on the user's own rows. HuggingFace would add ~2 GB
of dependency and a pretrained LANGUAGE model, which is a different product
decision: a research harness fitting a sequence model to numeric columns has no
tokeniser question to answer and no corpus to transfer from.

EVERY DEFAULT HERE IS SMALL ON PURPOSE. This runs in-process on a local CPU
(measured: torch 2.14.0+cpu, 4 threads). ``deep.py`` refuses a configuration
whose MEASURED pilot says it will not fit the project's ceilings, so a bigger
default would not buy capacity -- it would only move the refusal earlier.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

import torch
from torch import nn

from app.schemas import model as model_contract

# ---------------------------------------------------------------------------
# The shapes. A shape is a claim about the ROWS, not about the columns.
# ---------------------------------------------------------------------------
#: Rows are exchangeable. Row 7 could be row 700 and nothing about the problem
#: changes. This is what a CSV of customers, transactions or measurements is
#: unless something says otherwise.
TABULAR = "tabular"
#: Rows are ORDERED and the order carries information. Requires a clock --
#: `dataset_nature.TEMPORAL` with an order column.
SEQUENCE = "sequence"
#: Values are laid out on a grid with neighbourhood structure (an image, a
#: spectrogram). No loader in this repo produces one from a CSV yet; the shape
#: is declared because a CNN is honestly for it, and `deep.py` says so rather
#: than pretending a CSV is an image.
GRID = "grid"
DATA_SHAPES = (TABULAR, SEQUENCE, GRID)

#: The objective of an unsupervised reconstruction fit. Deliberately NOT one of
#: `model_engine._infer_task`'s outputs: those are all supervised, and an
#: autoencoder has no target column, so it cannot be a "regression" without
#: inventing one. `model_contract.class_balance_record` reads it as
#: not-applicable, which is the correct reading.
RECONSTRUCTION = "reconstruction"

#: The supervised tasks, READ from the contract module rather than retyped, so
#: a fifth task added there cannot leave this catalogue quietly rejecting it.
#: `_infer_task` returns exactly these three.
SUPERVISED_TASKS = tuple(model_contract.CLASSIFICATION_TASKS) + ("regression",)

SUPERVISED = "supervised"
UNSUPERVISED = "unsupervised"


@dataclass(frozen=True)
class Architecture:
    """One architecture: what it is for, what it refuses, and how to build it."""

    key: str
    name: str
    #: Every shape this architecture is honestly for. A tuple rather than one
    #: value because a convolution genuinely applies to both a grid and a 1-D
    #: sequence, and collapsing that to one shape would either forbid images or
    #: license an LSTM-style mistake.
    shapes: tuple[str, ...]
    supervision: str
    #: The tasks this can be fitted to. `deep.train_deep` refuses anything else
    #: rather than producing an output layer the loss does not match.
    tasks: tuple[str, ...]
    #: Stated per architecture rather than derived from `shapes`, because the
    #: CNN breaks the derivation: it declares GRID as well, yet the only route
    #: from a CSV into it is a 1-D convolution over ROW ORDER -- and with no
    #: clock that order is the file's sort, not the data's.
    requires_order: bool
    why: str
    #: Hyperparameters. `deep.train_deep` merges caller overrides over these and
    #: reports the merged dict, so a run's settings are never implicit.
    defaults: dict[str, Any]
    #: (n_features, n_outputs, cfg) -> module. For a SEQUENCE architecture the
    #: module is handed (batch, window, n_features); for a tabular one,
    #: (batch, n_features).
    build: Callable[[int, int, dict[str, Any]], nn.Module] = field(repr=False)


# ---------------------------------------------------------------------------
# Trunks. Each turns (batch, window, features) into (batch, hidden); the head
# that follows is one Linear, so the supervised output layer is defined once.
# ---------------------------------------------------------------------------
class _LastStep(nn.Module):
    """The recurrent state after the LAST step of the window.

    One class for RNN, LSTM and GRU: all three return ``(output, state)`` where
    ``output`` is the per-step hidden sequence, so ``output[:, -1, :]`` is the
    final state for every one of them. Reading ``state`` instead would need a
    branch, because LSTM hands back a ``(h, c)`` tuple and the others a bare
    tensor -- a branch whose only job is to produce the tensor already in hand.
    """

    def __init__(self, rnn: nn.Module) -> None:
        super().__init__()
        self.rnn = rnn

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out, _state = self.rnn(x)
        return out[:, -1, :]


class _Conv1dTrunk(nn.Module):
    """A 1-D convolution over the window, max-pooled to one vector per row."""

    def __init__(self, n_features: int, channels: int, kernel: int, dropout: float) -> None:
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv1d(n_features, channels, kernel_size=kernel, padding=kernel // 2),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Conv1d(channels, channels, kernel_size=kernel, padding=kernel // 2),
            nn.ReLU(),
            # Adaptive, not a fixed pool: the window is a run-time setting and a
            # fixed pool would silently change the head's input width with it.
            nn.AdaptiveMaxPool1d(1),
            nn.Flatten(),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # (batch, window, features) -> (batch, features, window): Conv1d
        # convolves over the LAST axis, and the axis we mean is time.
        return self.net(x.transpose(1, 2))


class _TransformerTrunk(nn.Module):
    """A small encoder stack, mean-pooled over the window.

    The positional embedding is a LEARNED table of ``window`` vectors, not the
    sinusoidal encoding. Sinusoids exist so a model can extrapolate to lengths
    it never saw in training; the window here is a fixed run-time setting and
    every batch is exactly that long, so the table is both exact and shorter.
    """

    def __init__(self, n_features: int, d_model: int, nhead: int, layers: int,
                 window: int, dropout: float) -> None:
        super().__init__()
        self.project = nn.Linear(n_features, d_model)
        self.positions = nn.Parameter(torch.zeros(1, window, d_model))
        layer = nn.TransformerEncoderLayer(
            d_model=d_model, nhead=nhead, dim_feedforward=d_model * 2,
            dropout=dropout, batch_first=True,
        )
        self.encoder = nn.TransformerEncoder(layer, num_layers=layers)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = self.project(x) + self.positions[:, : x.shape[1], :]
        return self.encoder(h).mean(dim=1)


# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------
def _mlp(n_features: int, n_outputs: int, cfg: dict[str, Any]) -> nn.Module:
    h = int(cfg["hidden"])
    return nn.Sequential(
        nn.Linear(n_features, h), nn.ReLU(), nn.Dropout(float(cfg["dropout"])),
        nn.Linear(h, h), nn.ReLU(),
        nn.Linear(h, n_outputs),
    )


def _autoencoder(n_features: int, n_outputs: int, cfg: dict[str, Any]) -> nn.Module:
    """Encoder down to `latent`, decoder back out to the input width.

    `deep.py` clamps `latent` below `n_features` and says so in a caveat: a
    bottleneck at least as wide as its input can learn the identity, and then
    the reconstruction error is near zero for every row -- including the rows
    the anomaly score is supposed to single out.
    """
    h, latent = int(cfg["hidden"]), int(cfg["latent"])
    return nn.Sequential(
        nn.Linear(n_features, h), nn.ReLU(),
        nn.Linear(h, latent), nn.ReLU(),
        nn.Linear(latent, h), nn.ReLU(),
        nn.Linear(h, n_outputs),
    )


def _cnn(n_features: int, n_outputs: int, cfg: dict[str, Any]) -> nn.Module:
    channels = int(cfg["channels"])
    return nn.Sequential(
        _Conv1dTrunk(n_features, channels, int(cfg["kernel"]), float(cfg["dropout"])),
        nn.Linear(channels, n_outputs),
    )


def _recurrent(kind: type[nn.Module]) -> Callable[[int, int, dict[str, Any]], nn.Module]:
    def build(n_features: int, n_outputs: int, cfg: dict[str, Any]) -> nn.Module:
        h, layers = int(cfg["hidden"]), int(cfg["layers"])
        return nn.Sequential(
            _LastStep(kind(
                input_size=n_features, hidden_size=h, num_layers=layers,
                batch_first=True,
                # torch warns (and ignores it) when dropout is set on a
                # single-layer recurrence, because there is no gap between
                # layers to drop in.
                dropout=float(cfg["dropout"]) if layers > 1 else 0.0,
            )),
            nn.Linear(h, n_outputs),
        )

    return build


def _transformer(n_features: int, n_outputs: int, cfg: dict[str, Any]) -> nn.Module:
    d_model = int(cfg["d_model"])
    nhead = int(cfg["nhead"])
    if d_model % nhead:
        raise ValueError(
            f"d_model={d_model} is not divisible by nhead={nhead}; multi-head attention "
            f"splits d_model across the heads. Set d_model to a multiple of {nhead}."
        )
    return nn.Sequential(
        _TransformerTrunk(n_features, d_model, nhead, int(cfg["layers"]),
                          int(cfg["window"]), float(cfg["dropout"])),
        nn.Linear(d_model, n_outputs),
    )


# Shared training knobs. Named once: an architecture that quietly trained for a
# different number of epochs than its neighbour would make two runs
# incomparable for a reason nothing recorded.
_TRAINING_DEFAULTS: dict[str, Any] = {
    "max_epochs": 60,
    "batch": 64,
    "lr": 1e-3,
    "dropout": 0.1,
    # Early stopping. `patience` epochs with no improvement of more than
    # `min_delta` on the VALIDATION split ends the run; `deep.py` records the
    # epoch it stopped at and the epoch it kept.
    "patience": 8,
    "min_delta": 1e-4,
}
_SEQUENCE_DEFAULTS: dict[str, Any] = {**_TRAINING_DEFAULTS, "window": 16}


CATALOGUE: dict[str, Architecture] = {
    a.key: a for a in (
        Architecture(
            key="mlp",
            name="Multi-layer perceptron",
            shapes=(TABULAR,),
            supervision=SUPERVISED,
            tasks=SUPERVISED_TASKS,
            requires_order=False,
            why=(
                "the general-purpose feed-forward net for rows that are exchangeable. On "
                "tabular data a gradient-boosted tree usually beats it (Grinsztajn et al. "
                "2022, NeurIPS D&B), which is why every run is reported against the sklearn "
                "champion rather than on its own."
            ),
            defaults={**_TRAINING_DEFAULTS, "hidden": 64},
            build=_mlp,
        ),
        Architecture(
            key="autoencoder",
            name="Autoencoder (reconstruction / anomaly score)",
            shapes=(TABULAR,),
            supervision=UNSUPERVISED,
            tasks=(RECONSTRUCTION,),
            requires_order=False,
            why=(
                "no target column at all: it is scored on how well it rebuilds its own input, "
                "which is an objective that can be MEASURED on held-out rows rather than "
                "asserted. Per-row reconstruction error doubles as an anomaly score -- the "
                "rows the model rebuilds worst are the rows least like the rest of the file."
            ),
            defaults={**_TRAINING_DEFAULTS, "hidden": 32, "latent": 8},
            build=_autoencoder,
        ),
        Architecture(
            key="cnn",
            name="1-D convolutional network",
            shapes=(GRID, SEQUENCE),
            supervision=SUPERVISED,
            tasks=SUPERVISED_TASKS,
            # See Architecture.requires_order: GRID is declared because that is
            # what a CNN is honestly for, but nothing in this repo loads a grid
            # out of a CSV, so the only reachable route is a convolution over
            # row order -- which needs a clock.
            requires_order=True,
            why=(
                "convolution finds LOCAL patterns that repeat: an edge in an image, a spike "
                "shape in a window of a series. Over CSV rows it convolves the row order, so "
                "it is only meaningful when that order means something."
            ),
            defaults={**_SEQUENCE_DEFAULTS, "channels": 32, "kernel": 3},
            build=_cnn,
        ),
        Architecture(
            key="rnn",
            name="Simple recurrent network",
            shapes=(SEQUENCE,),
            supervision=SUPERVISED,
            tasks=SUPERVISED_TASKS,
            requires_order=True,
            why=(
                "the smallest recurrence: state carried step to step, no gates. Cheapest of "
                "the three, and the one that loses long-range signal first (vanishing "
                "gradients) -- try it before assuming an LSTM is needed."
            ),
            defaults={**_SEQUENCE_DEFAULTS, "hidden": 32, "layers": 1},
            build=_recurrent(nn.RNN),
        ),
        Architecture(
            key="lstm",
            name="LSTM",
            shapes=(SEQUENCE,),
            supervision=SUPERVISED,
            tasks=SUPERVISED_TASKS,
            requires_order=True,
            why=(
                "gated recurrence with a cell state, so signal survives many steps. The "
                "default choice for an ordered series -- and the default MISTAKE on unordered "
                "rows, where it fits the file's sort order and reports a real-looking score."
            ),
            defaults={**_SEQUENCE_DEFAULTS, "hidden": 32, "layers": 1},
            build=_recurrent(nn.LSTM),
        ),
        Architecture(
            key="gru",
            name="GRU",
            shapes=(SEQUENCE,),
            supervision=SUPERVISED,
            tasks=SUPERVISED_TASKS,
            requires_order=True,
            why=(
                "an LSTM with one gate fewer and roughly three quarters of the parameters. "
                "Comparable accuracy on short sequences at lower cost, which matters when the "
                "budget is a local CPU."
            ),
            defaults={**_SEQUENCE_DEFAULTS, "hidden": 32, "layers": 1},
            build=_recurrent(nn.GRU),
        ),
        Architecture(
            key="transformer",
            name="Transformer encoder",
            shapes=(SEQUENCE,),
            supervision=SUPERVISED,
            tasks=SUPERVISED_TASKS,
            requires_order=True,
            why=(
                "self-attention over the whole window at once, so step 1 reaches step 16 "
                "directly instead of through 15 recurrent hops. Randomly initialised and "
                "fitted here on the user's own rows -- it is an architecture, not a "
                "pretrained language model."
            ),
            defaults={**_SEQUENCE_DEFAULTS, "d_model": 32, "nhead": 4, "layers": 1},
            build=_transformer,
        ),
    )
}

#: The enum a capability's `input_schema` should carry. Derived from the
#: catalogue, never retyped: a registration that lists architectures by hand is
#: the one-fact-enumerated-twice defect, and it fails as a silently rejected
#: argument rather than as an error.
ARCHITECTURE_KEYS = tuple(CATALOGUE)


def get(key: str) -> Architecture:
    """One architecture by key, or a ValueError that says what the keys are."""
    try:
        return CATALOGUE[key]
    except KeyError:
        raise ValueError(
            f"no deep architecture named {key!r}. Available: {', '.join(ARCHITECTURE_KEYS)}."
        ) from None


def for_shape(shape: str) -> tuple[Architecture, ...]:
    """Every architecture honestly applicable to data of this shape.

    The reason the catalogue is a catalogue: a caller holding
    `dataset_nature`'s verdict can ask what may be fitted, instead of picking a
    name and discovering the refusal after the budget is spent (house rule: a
    control that will refuse must not offer itself).
    """
    return tuple(a for a in CATALOGUE.values() if shape in a.shapes)
