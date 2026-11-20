import numpy as np
import torch
import torch.nn as nn
from pydantic import BaseModel
from sklearn.datasets import load_digits
from sklearn.model_selection import train_test_split


class Experiment:
    class Config(BaseModel):
        test_fraction: float = 0.2
        scheme: str
        activation: str = "ReLU"
        hidden_units: int
        batch_size: int = 32
        epochs: int = 40
        l2_penalty: float = 0.01
        learning_rate: float
        optimizer: str = "Adam"

    def run(self, cfg, ctx) -> None:
        seed = ctx.seed
        np.random.seed(seed)
        torch.manual_seed(seed)
        X, y = load_digits(return_X_y=True)
        Xtr, Xte, ytr, yte = train_test_split(
            X, y, test_size=cfg.test_fraction, random_state=seed)
        mu = Xtr.mean(0)
        sd = Xtr.std(0)
        sd[sd == 0] = 1.0
        Xtr = (Xtr - mu) / sd
        Xte = (Xte - mu) / sd
        L0 = ctx.fidelity == "L0"
        if L0:
            Xtr, ytr = Xtr[:128], ytr[:128]
        epochs = 2 if L0 else cfg.epochs
        Xtr = torch.tensor(Xtr, dtype=torch.float32)
        Xte = torch.tensor(Xte, dtype=torch.float32)
        ytr = torch.tensor(ytr, dtype=torch.long)
        yte = torch.tensor(yte, dtype=torch.long)

        # scheme: pytorch_default (nn.Linear default init)
        model = nn.Sequential(nn.Linear(64, cfg.hidden_units), nn.ReLU(),
                              nn.Linear(cfg.hidden_units, 10))
        opt = torch.optim.Adam(model.parameters(), lr=cfg.learning_rate)
        lossf = nn.CrossEntropyLoss()
        g = torch.Generator().manual_seed(seed)
        n = len(Xtr)
        acc = 0.0
        for ep in range(epochs):
            if ctx.should_stop():
                break
            perm = torch.randperm(n, generator=g)
            tot = 0.0
            for i in range(0, n, cfg.batch_size):
                idx = perm[i:i + cfg.batch_size]
                out = model(Xtr[idx])
                loss = lossf(out, ytr[idx])
                reg = sum((m.weight ** 2).sum() for m in model if isinstance(m, nn.Linear))
                total = loss + cfg.l2_penalty * reg
                opt.zero_grad()
                total.backward()
                opt.step()
                tot += loss.item() * len(idx)
            model.eval()
            with torch.no_grad():
                acc = (model(Xte).argmax(1) == yte).float().mean().item() * 100.0
            model.train()
            ctx.log("loss", tot / n, ep, "train")
            ctx.log("test_accuracy", acc, ep, "test")
        ctx.log("final_test_accuracy", acc, epochs, "test")
