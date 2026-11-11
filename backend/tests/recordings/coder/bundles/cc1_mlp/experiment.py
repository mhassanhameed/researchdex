import numpy as np
import torch
from pydantic import BaseModel
from sklearn.datasets import load_digits
from sklearn.model_selection import train_test_split


class Experiment:
    class Config(BaseModel):
        test_fraction: float = 0.2
        scheme: str
        hidden_units: int
        batch_size: int = 64
        epochs: int = 40
        learning_rate: float
        optimizer: str = "Adam"
        weight_decay_l2: float = 0.0001

    def run(self, cfg, ctx):
        if cfg.scheme != "pytorch_default":
            raise ValueError("only pytorch_default init is implemented")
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
        Xtr = torch.tensor(Xtr, dtype=torch.float32)
        Xte = torch.tensor(Xte, dtype=torch.float32)
        ytr = torch.tensor(ytr, dtype=torch.long)
        yte = torch.tensor(yte, dtype=torch.long)
        epochs = cfg.epochs
        if ctx.fidelity == "L0":
            epochs = 2
            Xtr, ytr = Xtr[:256], ytr[:256]
        model = torch.nn.Sequential(
            torch.nn.Linear(64, cfg.hidden_units), torch.nn.ReLU(),
            torch.nn.Linear(cfg.hidden_units, 10))
        opt = torch.optim.Adam(model.parameters(), lr=cfg.learning_rate,
                               weight_decay=cfg.weight_decay_l2)
        lossf = torch.nn.CrossEntropyLoss()
        g = torch.Generator().manual_seed(seed)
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
                acc = (model(Xte).argmax(1) == yte).float().mean().item() * 100
            ctx.log("loss", tot / n, ep, "train")
            ctx.log("test_accuracy", acc, ep, "test")
        ctx.log("final_test_accuracy", acc, epochs, "test")
