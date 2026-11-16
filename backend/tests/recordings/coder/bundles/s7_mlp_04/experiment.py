import numpy as np
import torch
from pydantic import BaseModel
from sklearn.datasets import load_digits
from sklearn.model_selection import train_test_split


class Experiment:
    class Config(BaseModel):
        test_fraction: float = 0.3
        scheme: str
        hidden_units: int
        batch_size: int = 32
        epochs: int = 20
        learning_rate: float
        optimizer: str = "Adam"
        weight_decay: float = 0.0001

    def run(self, cfg, ctx):
        seed = int(ctx.seed)
        torch.manual_seed(seed)
        rng = np.random.RandomState(seed)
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
            Xtr, ytr = Xtr[:128], ytr[:128]
            Xte, yte = Xte[:128], yte[:128]
            epochs = 2
        Xtr = torch.tensor(Xtr, dtype=torch.float32)
        Xte = torch.tensor(Xte, dtype=torch.float32)
        ytr = torch.tensor(ytr, dtype=torch.long)
        yte = torch.tensor(yte, dtype=torch.long)

        model = torch.nn.Sequential(
            torch.nn.Linear(64, cfg.hidden_units), torch.nn.ReLU(),
            torch.nn.Linear(cfg.hidden_units, 10))
        if cfg.scheme == "xavier_uniform":
            for m in model:
                if isinstance(m, torch.nn.Linear):
                    torch.nn.init.xavier_uniform_(m.weight)
                    torch.nn.init.zeros_(m.bias)
        # "pytorch_default": keep nn.Linear default init
        opt = torch.optim.Adam(model.parameters(), lr=cfg.learning_rate,
                               weight_decay=cfg.weight_decay)
        lossf = torch.nn.CrossEntropyLoss()
        n = len(Xtr)
        acc = 0.0
        for ep in range(epochs):
            if ctx.should_stop():
                break
            model.train()
            perm = rng.permutation(n)
            tot = 0.0
            for i in range(0, n, cfg.batch_size):
                idx = torch.tensor(perm[i:i + cfg.batch_size])
                opt.zero_grad()
                loss = lossf(model(Xtr[idx]), ytr[idx])
                loss.backward()
                opt.step()
                tot += loss.item() * len(idx)
            ctx.log("loss", tot / n, ep + 1, "train")
            model.eval()
            with torch.no_grad():
                acc = (model(Xte).argmax(1) == yte).float().mean().item() * 100.0
            ctx.log("test_accuracy", acc, ep + 1, "test")
        ctx.log("final_test_accuracy", acc, epochs, "test")
