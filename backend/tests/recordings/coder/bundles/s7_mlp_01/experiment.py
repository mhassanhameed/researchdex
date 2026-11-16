import numpy as np
import torch
from pydantic import BaseModel


class Experiment:
    class Config(BaseModel):
        test_fraction: float = 0.3
        scheme: str
        activation: str = "ReLU"
        hidden_units: int
        batch_size: int = 16
        epochs: int = 30
        l2_penalty: float = 0.01
        learning_rate: float
        optimizer: str = "Adam"

    def run(self, cfg, ctx):
        from sklearn.datasets import load_digits
        from sklearn.model_selection import train_test_split
        seed = ctx.seed
        torch.manual_seed(seed)
        np.random.seed(seed)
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
            Xtr, ytr = Xtr[:160], ytr[:160]
            epochs = 2
        Xtr = torch.tensor(Xtr, dtype=torch.float32)
        Xte = torch.tensor(Xte, dtype=torch.float32)
        ytr = torch.tensor(ytr, dtype=torch.long)
        yte = torch.tensor(yte, dtype=torch.long)
        act = torch.nn.ReLU() if cfg.activation.lower() == "relu" else torch.nn.Tanh()
        model = torch.nn.Sequential(
            torch.nn.Linear(64, cfg.hidden_units), act,
            torch.nn.Linear(cfg.hidden_units, 10))
        opt = torch.optim.Adam(model.parameters(), lr=cfg.learning_rate,
                               weight_decay=cfg.l2_penalty)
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
                acc = (model(Xte).argmax(1) == yte).float().mean().item() * 100.0
            ctx.log("loss", tot / n, ep + 1, "train")
            ctx.log("test_accuracy", acc, ep + 1, "test")
        ctx.log("final_test_accuracy", acc, epochs, "test")
