"""Neural posterior estimation (EVALUATION_PLAN v1.2 item 1; blueprint §12.3 step 4).

q(theta | x) is a mixture-density network on a 1D-CNN embedding of the observables x (channels
x grid). Continuous unknowns live in their unconstrained, standardised box; at most one
categorical unknown gets its own softmax head, and the continuous mixture is conditioned on its
one-hot value (mixed NPE). Posterior samples are kept inside the prior box by rejection (the
leaked share is reported). Training adds the digitisation sigma as Gaussian noise to x.

Sequential rounds are truncated (TSNPE): the next proposal is the prior restricted to the
region where q(theta | x_o) is above its 1e-4 quantile, so the plain NPE loss stays valid.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import torch
from torch import nn

COMPONENTS = 5
EMBED = 32
MAX_DRAWS = 2_000_000  # rejection-sampling cap per observation (in-box share >= n / 2e6)
BATCH_MAX = 65_536


class SamplingError(RuntimeError):
    """q(theta | x) has (almost) no mass inside the prior box for this x."""


@dataclass(frozen=True)
class ParamSpec:
    name: str
    kind: str  # "continuous" | "categorical"
    low: float = 0.0  # unconstrained bounds (continuous)
    high: float = 1.0
    categories: tuple[str, ...] = ()


@dataclass
class Problem:
    params: list[ParamSpec]
    seed: int = 0

    @property
    def continuous(self) -> list[int]:
        return [i for i, p in enumerate(self.params) if p.kind == "continuous"]

    @property
    def categorical(self) -> int | None:
        found = [i for i, p in enumerate(self.params) if p.kind == "categorical"]
        if len(found) > 1:
            raise ValueError("at most one categorical unknown is supported")
        return found[0] if found else None

    @property
    def n_categories(self) -> int:
        index = self.categorical
        return len(self.params[index].categories) if index is not None else 0

    def lows_highs(self) -> tuple[np.ndarray, np.ndarray]:
        lows = np.array([self.params[i].low for i in self.continuous], dtype=float)
        highs = np.array([self.params[i].high for i in self.continuous], dtype=float)
        return lows, highs

    def sample_prior(
        self, n: int, rng: np.random.Generator, allowed: list[int] | None = None
    ) -> np.ndarray:
        theta = np.zeros((n, len(self.params)))
        lows, highs = self.lows_highs()
        if self.continuous:
            theta[:, self.continuous] = rng.uniform(lows, highs, size=(n, len(self.continuous)))
        index = self.categorical
        if index is not None:
            choices = allowed if allowed is not None else list(range(self.n_categories))
            theta[:, index] = rng.choice(choices, size=n)
        return theta


class _Net(nn.Module):
    def __init__(self, channels: int, grid: int, k: int, n_cat: int) -> None:
        super().__init__()
        self.k, self.n_cat = k, n_cat
        self.embed = nn.Sequential(
            nn.Conv1d(channels, 16, 5, padding=2),
            nn.ReLU(),
            nn.Conv1d(16, 16, 5, stride=2, padding=2),
            nn.ReLU(),
            nn.Conv1d(16, 16, 5, stride=2, padding=2),
            nn.ReLU(),
            nn.Flatten(),
        )
        with torch.no_grad():
            flat = self.embed(torch.zeros(1, channels, grid)).shape[1]
        self.head = nn.Sequential(nn.Linear(flat, 64), nn.ReLU(), nn.Linear(64, EMBED), nn.ReLU())
        self.cat_head = nn.Linear(EMBED, n_cat) if n_cat else None
        if k:
            tril = k * (k + 1) // 2
            size = COMPONENTS * (1 + k + tril)
            self.mdn = nn.Sequential(nn.Linear(EMBED + n_cat, 64), nn.ReLU(), nn.Linear(64, size))
        indices = torch.tril_indices(k, k) if k else torch.zeros(2, 0, dtype=torch.long)
        self.rows: torch.Tensor = indices[0]
        self.cols: torch.Tensor = indices[1]

    def features(self, x: torch.Tensor) -> torch.Tensor:
        out: torch.Tensor = self.head(self.embed(x))
        return out

    def mixture(
        self, h: torch.Tensor, cat: torch.Tensor | None
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        if cat is not None and self.n_cat:
            h = torch.cat([h, nn.functional.one_hot(cat, self.n_cat).float()], dim=1)
        out = self.mdn(h)
        k, n = self.k, h.shape[0]
        logits = out[:, :COMPONENTS]
        means = out[:, COMPONENTS : COMPONENTS * (1 + k)].reshape(n, COMPONENTS, k)
        raw = out[:, COMPONENTS * (1 + k) :].reshape(n, COMPONENTS, -1)
        scale = torch.zeros(n, COMPONENTS, k, k)
        scale[:, :, self.rows, self.cols] = raw
        diag = torch.arange(k)
        scale[:, :, diag, diag] = nn.functional.softplus(scale[:, :, diag, diag]) + 1e-3
        return logits, means, scale

    def log_prob(self, z: torch.Tensor, cat: torch.Tensor | None, x: torch.Tensor) -> torch.Tensor:
        h = self.features(x)
        total = torch.zeros(x.shape[0])
        if self.cat_head is not None and cat is not None:
            total = total + torch.log_softmax(self.cat_head(h), dim=1).gather(1, cat[:, None])[:, 0]
        if self.k:
            logits, means, scale = self.mixture(h, cat)
            dist = torch.distributions.MultivariateNormal(means, scale_tril=scale)
            comp = dist.log_prob(z[:, None, :])
            total = total + torch.logsumexp(torch.log_softmax(logits, dim=1) + comp, dim=1)
        return total


@dataclass
class Posterior:
    """A trained q(theta | x). Works in the unconstrained theta space of the Problem."""

    problem: Problem
    net: _Net
    x_mean: np.ndarray
    x_std: np.ndarray
    z_mean: np.ndarray
    z_std: np.ndarray
    history: dict[str, Any] = field(default_factory=dict)

    def _x(self, x: np.ndarray) -> torch.Tensor:
        return torch.as_tensor((x - self.x_mean) / self.x_std, dtype=torch.float32)

    def sample(
        self, x: np.ndarray, n: int, rng: np.random.Generator, *, max_draws: int = MAX_DRAWS
    ) -> tuple[np.ndarray, float]:
        """n samples inside the prior box for one observation x (C, G); and the leaked share.

        Exact rejection sampling of q truncated to the box. Draws grow until n are inside or
        `max_draws` were drawn: a posterior at the edge of the box (a held-out simulation whose
        theta is near a bound) may leak most of its mass and still be sampled, only slower.
        """
        problem = self.problem
        lows, highs = problem.lows_highs()
        kept: list[np.ndarray] = []
        drawn = accepted = 0
        generator = torch.Generator().manual_seed(int(rng.integers(2**31)))
        with torch.no_grad():
            h = self.net.features(self._x(x[None]))
            batch = max(n, 256)
            while drawn < max_draws:
                theta = np.zeros((batch, len(problem.params)))
                cat_t = None
                if problem.categorical is not None and self.net.cat_head is not None:
                    probs = torch.softmax(self.net.cat_head(h), dim=1)[0]
                    cat_t = torch.multinomial(probs, batch, replacement=True, generator=generator)
                    theta[:, problem.categorical] = cat_t.numpy()
                if self.net.k:
                    logits, means, scale = self.net.mixture(h.expand(batch, -1), cat_t)
                    comp = torch.multinomial(torch.softmax(logits, dim=1), 1, generator=generator)[
                        :, 0
                    ]
                    pick = torch.arange(batch)
                    eps = torch.randn(batch, self.net.k, 1, generator=generator)
                    z = means[pick, comp] + (scale[pick, comp] @ eps)[:, :, 0]
                    cont = z.numpy() * self.z_std + self.z_mean
                    theta[:, problem.continuous] = cont
                    inside = np.all((cont >= lows) & (cont <= highs), axis=1)
                else:
                    inside = np.ones(batch, dtype=bool)
                drawn += batch
                accepted += int(inside.sum())
                kept.append(theta[inside])
                have = sum(len(k) for k in kept)
                if have >= n:
                    break
                # Size the next batch for what is still missing at the share seen so far.
                share = max(accepted / drawn, 1.0 / drawn)
                batch = int(min(BATCH_MAX, max(batch, (n - have) / share * 1.2)))
        samples = np.vstack(kept)[:n] if kept else np.zeros((0, len(problem.params)))
        if len(samples) < n:
            raise SamplingError(
                f"the posterior puts almost no mass inside the prior box ({accepted} of "
                f"{drawn} draws inside, {n} needed)"
            )
        return samples, 1.0 - accepted / max(drawn, 1)

    def log_prob(self, theta: np.ndarray, x: np.ndarray) -> np.ndarray:
        """log q(theta | x) for many theta and one x (in the standardised z space)."""
        problem = self.problem
        with torch.no_grad():
            xs = self._x(np.repeat(x[None], len(theta), axis=0))
            z = torch.as_tensor(
                (theta[:, problem.continuous] - self.z_mean) / self.z_std, dtype=torch.float32
            )
            cat = (
                torch.as_tensor(theta[:, problem.categorical], dtype=torch.long)
                if problem.categorical is not None
                else None
            )
            return np.asarray(self.net.log_prob(z, cat, xs).numpy(), dtype=float)

    def category_probabilities(self, x: np.ndarray) -> np.ndarray | None:
        if self.net.cat_head is None:
            return None
        with torch.no_grad():
            h = self.net.features(self._x(x[None]))
            return np.asarray(torch.softmax(self.net.cat_head(h), dim=1)[0].numpy(), dtype=float)


def train(
    problem: Problem,
    theta: np.ndarray,
    x: np.ndarray,
    sigma: np.ndarray | None = None,
    *,
    max_epochs: int = 1500,
    patience: int = 50,
    batch_size: int = 64,
) -> Posterior:
    """Fit q(theta | x) by maximum likelihood with early stopping on a 10% validation split."""
    if theta.shape[0] != x.shape[0] or x.ndim != 3:
        raise ValueError("theta (n, k) and x (n, channels, grid) must have the same n")
    torch.manual_seed(problem.seed)
    rng = np.random.default_rng(problem.seed)
    n = len(theta)
    order = rng.permutation(n)
    n_val = max(1, n // 10)
    val, fit = order[:n_val], order[n_val:]
    noise = np.zeros_like(x[0]) if sigma is None else np.asarray(sigma, dtype=float)
    x_mean = x[fit].mean(axis=0)
    x_std = x[fit].std(axis=0) + noise + 1e-6
    cont = problem.continuous
    z_raw = theta[:, cont]
    z_mean = z_raw[fit].mean(axis=0) if cont else np.zeros(0)
    z_std = (z_raw[fit].std(axis=0) + 1e-6) if cont else np.ones(0)
    net = _Net(x.shape[1], x.shape[2], len(cont), problem.n_categories)
    optimiser = torch.optim.Adam(net.parameters(), lr=1e-3)
    # Halve the step on a plateau: a noisy fixed step leaves the mixture biased (SBC sees it).
    schedule = torch.optim.lr_scheduler.ReduceLROnPlateau(
        optimiser, factor=0.5, patience=10, min_lr=1e-5
    )

    def tensors(idx: np.ndarray, noisy: bool) -> tuple[Any, ...]:
        xs = x[idx] + (rng.normal(size=x[idx].shape) * noise if noisy else 0.0)
        xt = torch.as_tensor((xs - x_mean) / x_std, dtype=torch.float32)
        zt = torch.as_tensor((z_raw[idx] - z_mean) / z_std, dtype=torch.float32)
        ct = (
            torch.as_tensor(theta[idx, problem.categorical], dtype=torch.long)
            if problem.categorical is not None
            else None
        )
        return zt, ct, xt

    best, best_state, waited, epochs = math.inf, None, 0, 0
    val_t = tensors(val, noisy=False)
    for epoch in range(1, max_epochs + 1):
        epochs = epoch
        net.train()
        shuffled = fit[rng.permutation(len(fit))]
        for start in range(0, len(fit), batch_size):
            idx = shuffled[start : start + batch_size]
            zt, ct, xt = tensors(idx, noisy=True)
            loss = -net.log_prob(zt, ct, xt).mean()
            optimiser.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 5.0)
            optimiser.step()
        net.eval()
        with torch.no_grad():
            current = float(-net.log_prob(*val_t).mean())
        schedule.step(current)
        if current < best - 1e-4:
            best, waited = current, 0
            best_state = {k: v.clone() for k, v in net.state_dict().items()}
        else:
            waited += 1
            if waited >= patience:
                break
    if best_state is not None:
        net.load_state_dict(best_state)
    net.eval()
    return Posterior(
        problem, net, x_mean, x_std, z_mean, z_std,
        history={"epochs": epochs, "val_loss": best, "n_train": len(fit)},
    )  # fmt: skip


def truncated_proposal(
    posterior: Posterior,
    x_o: np.ndarray,
    n: int,
    rng: np.random.Generator,
    *,
    epsilon: float = 1e-4,
    reference: int = 20_000,
    max_draws: int = 4_000_000,
) -> tuple[np.ndarray, dict[str, float]]:
    """n prior draws restricted to where log q(theta | x_o) is above its epsilon quantile."""
    samples, _ = posterior.sample(x_o, reference, rng)
    threshold = float(np.quantile(posterior.log_prob(samples, x_o), epsilon))
    problem = posterior.problem
    allowed = None
    probs = posterior.category_probabilities(x_o)
    if probs is not None:
        allowed = [int(i) for i in np.flatnonzero(probs >= 1e-3)] or [int(np.argmax(probs))]
    kept: list[np.ndarray] = []
    drawn = 0
    while sum(len(k) for k in kept) < n and drawn < max_draws:
        candidates = problem.sample_prior(20_000, rng, allowed)
        drawn += len(candidates)
        keep = posterior.log_prob(candidates, x_o) >= threshold
        kept.append(candidates[keep])
    found = np.vstack(kept) if kept else np.zeros((0, len(problem.params)))
    if len(found) < n:
        raise RuntimeError("the truncated region is too small to sample")
    return found[:n], {"threshold": threshold, "acceptance": float(len(found) / drawn)}
