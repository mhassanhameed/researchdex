import numpy as np
import torch
from pydantic import BaseModel


class Experiment:
    class Config(BaseModel):
        test_fraction: float = 0.2
        scheme: str
        activation: str = "ReLU"
        hidden_units: int
        batch_size: int = 64
        epochs: int = 40
        learning_rate: float
        optimizer: str = "Adam"
        weight_decay: float = 0.0001

    def run(self, cfg, ctx) -> None:
        from sklearn.datasets import load_digits
        from sklearn.model_selection import train_test_split

        torch.manual_seed(ctx.seed)
        np.random.seed(ctx.seed)
        X, y = load_digits(return_X_y=True)
        Xtr, Xte, ytr, yte = train_test_split(
            X, y, test_size=cfg.test_fraction, random_state=ctx.seed, stratify=y)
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

        act = torch.nn.ReLU() if cfg.activation == "ReLU" else torch.nn.Tanh()
        # scheme: pytorch_default (nn.Linear default init)
        model = torch.nn.Sequential(
            torch.nn.Linear(64, cfg.hidden_units), act,
            torch.nn.Linear(cfg.hidden_units, 10))
        opt = torch.optim.Adam(model.parameters(), lr=cfg.learning_rate,
                               weight_decay=cfg.weight_decay)
        lossf = torch.nn.CrossEntropyLoss()
        g = torch.Generator().manual_seed(ctx.seed)
        n = Xtr.shape[0]
        acc = 0.0
        for ep in range(epochs):
            if ctx.should_stop():
                break
            model.train()
            perm = torch.randperm(n, generator=g)
            tot = 0.0
            for i in range(0, n, cfg.batch_size):
                idx = perm[i:i + cfg.batch_size]
                opt.zero_grad()
                loss = lossf(model(Xtr[idx]), ytr[idx])
                loss.backward()
                opt.step()
                tot += loss.item() * len(idx)
            model.eval()
            with torch.no_grad():
                acc = (model(Xte).argmax(1) == yte).float().mean().item() * 100.0
            ctx.log("loss", tot / n, ep, "train")
            ctx.log("test_accuracy", acc, ep, "test")
        ctx.log("final_test_accuracy", acc, epochs, "test")
