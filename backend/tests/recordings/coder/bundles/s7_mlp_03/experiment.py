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
        hidden_units: int
        batch_size: int = 128
        epochs: int = 30
        learning_rate: float
        optimizer: str = "Adam"
        weight_decay: float = 0.0001

    def run(self, cfg, ctx):
        seed = int(ctx.seed)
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
        l0 = ctx.fidelity == "L0"
        epochs = 2 if l0 else cfg.epochs
        if l0:
            Xtr, ytr = Xtr[:256], ytr[:256]
        Xtr = torch.tensor(Xtr, dtype=torch.float32)
        Xte = torch.tensor(Xte, dtype=torch.float32)
        ytr = torch.tensor(ytr, dtype=torch.long)
        yte = torch.tensor(yte, dtype=torch.long)

        model = nn.Sequential(nn.Linear(64, cfg.hidden_units), nn.ReLU(),
                              nn.Linear(cfg.hidden_units, 10))
        # scheme "pytorch_default": keep nn.Linear default initialisation
        opt = torch.optim.Adam(model.parameters(), lr=cfg.learning_rate,
                               weight_decay=cfg.weight_decay)
        lossf = nn.CrossEntropyLoss()
        g = torch.Generator().manual_seed(seed)
        n = Xtr.shape[0]
        acc = 0.0
        for ep in range(epochs):
            if ctx.should_stop():
                break
            perm = torch.randperm(n, generator=g)
            tot = 0.0
            for i in range(0, n, cfg.batch_size):
                idx = perm[i:i + cfg.batch_size]
                opt.zero_grad()
                loss = lossf(model(Xtr[idx]), ytr[idx])
                loss.backward()
                opt.step()
                tot += loss.item() * len(idx)
            ctx.log("loss", tot / n, ep + 1, "train")
            with torch.no_grad():
                acc = (model(Xte).argmax(1) == yte).float().mean().item() * 100.0
            ctx.log("test_accuracy", acc, ep + 1, "test")
        ctx.log("final_test_accuracy", acc, epochs, "test")
