import numpy as np
import torch
from pydantic import BaseModel
from sklearn.datasets import load_digits
from sklearn.model_selection import train_test_split


class Experiment:
    class Config(BaseModel):
        test_fraction: float = 0.2
        scheme: str | None = None
        hidden_units: int
        batch_size: int = 128
        epochs: int = 50
        l2_penalty: float = 0.01
        learning_rate: float
        optimizer: str = "Adam"

    def run(self, cfg, ctx):
        seed = ctx.seed
        np.random.seed(seed)
        torch.manual_seed(seed)
        X, y = load_digits(return_X_y=True)
        Xtr, Xte, ytr, yte = train_test_split(
            X, y, test_size=cfg.test_fraction, random_state=seed, stratify=y)
        mu = Xtr.mean(0)
        sd = Xtr.std(0)
        sd[sd == 0] = 1.0
        Xtr = (Xtr - mu) / sd
        Xte = (Xte - mu) / sd
        epochs = cfg.epochs
        if ctx.fidelity == "L0":
            Xtr, ytr = Xtr[:256], ytr[:256]
            Xte, yte = Xte[:100], yte[:100]
            epochs = 2
        Xtr = torch.tensor(Xtr, dtype=torch.float32)
        Xte = torch.tensor(Xte, dtype=torch.float32)
        ytr = torch.tensor(ytr, dtype=torch.long)
        yte = torch.tensor(yte, dtype=torch.long)
        model = torch.nn.Sequential(
            torch.nn.Linear(64, cfg.hidden_units), torch.nn.ReLU(),
            torch.nn.Linear(cfg.hidden_units, 10))
        opt = torch.optim.Adam(model.parameters(), lr=cfg.learning_rate)
        g = torch.Generator().manual_seed(seed)
        n = Xtr.shape[0]
        for ep in range(epochs):
            if ctx.should_stop():
                break
            perm = torch.randperm(n, generator=g)
            tot = 0.0
            for i in range(0, n, cfg.batch_size):
                idx = perm[i:i + cfg.batch_size]
                out = model(Xtr[idx])
                ce = torch.nn.functional.cross_entropy(out, ytr[idx])
                l2 = sum((p ** 2).sum() for p in model.parameters())
                loss = ce + cfg.l2_penalty * l2
                opt.zero_grad()
                loss.backward()
                opt.step()
                tot += loss.item() * len(idx)
            ctx.log("loss", tot / n, ep, "train")
            with torch.no_grad():
                acc = (model(Xte).argmax(1) == yte).float().mean().item() * 100
            ctx.log("test_accuracy", acc, ep, "test")
        ctx.log("final_test_accuracy", acc, epochs, "test")
