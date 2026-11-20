import numpy as np
import torch
from torch import nn
from pydantic import BaseModel
from sklearn.datasets import load_digits
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler


class Experiment:
    class Config(BaseModel):
        test_fraction: float = 0.3
        hidden_units: int
        initialization: str
        batch_size: int = 32
        epochs: int = 50
        learning_rate: float
        optimizer: str = "Adam"
        weight_decay: float = 0.0001

    def run(self, cfg, ctx):
        seed = ctx.seed
        np.random.seed(seed)
        torch.manual_seed(seed)
        X, y = load_digits(return_X_y=True)
        Xtr, Xte, ytr, yte = train_test_split(
            X, y, test_size=cfg.test_fraction, random_state=seed)
        sc = StandardScaler().fit(Xtr)
        Xtr, Xte = sc.transform(Xtr), sc.transform(Xte)
        epochs = cfg.epochs
        if ctx.fidelity == "L0":
            Xtr, ytr = Xtr[:256], ytr[:256]
            epochs = 2
        Xtr = torch.tensor(Xtr, dtype=torch.float32)
        Xte = torch.tensor(Xte, dtype=torch.float32)
        ytr = torch.tensor(ytr, dtype=torch.long)
        yte = torch.tensor(yte, dtype=torch.long)

        model = nn.Sequential(nn.Linear(64, cfg.hidden_units), nn.ReLU(),
                              nn.Linear(cfg.hidden_units, 10))
        init = cfg.initialization.lower()
        for m in model:
            if isinstance(m, nn.Linear):
                if init in ("xavier", "glorot", "xavier_uniform", "glorot_uniform"):
                    nn.init.xavier_uniform_(m.weight)
                    nn.init.zeros_(m.bias)
                elif init in ("xavier_normal", "glorot_normal"):
                    nn.init.xavier_normal_(m.weight)
                    nn.init.zeros_(m.bias)
                elif init in ("kaiming", "he", "kaiming_normal", "he_normal"):
                    nn.init.kaiming_normal_(m.weight, nonlinearity="relu")
                    nn.init.zeros_(m.bias)
                elif init in ("kaiming_uniform", "he_uniform"):
                    nn.init.kaiming_uniform_(m.weight, nonlinearity="relu")
                    nn.init.zeros_(m.bias)
                elif init in ("normal", "gaussian"):
                    nn.init.normal_(m.weight, std=0.01)
                    nn.init.zeros_(m.bias)
                # otherwise: pytorch default init
        if cfg.optimizer.lower() != "adam":
            raise ValueError("only Adam supported")
        opt = torch.optim.Adam(model.parameters(), lr=cfg.learning_rate,
                               weight_decay=cfg.weight_decay)
        lossf = nn.CrossEntropyLoss()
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
            ctx.log("loss", tot / n, ep, "train")
            ctx.log("test_accuracy", acc, ep, "test")
        ctx.log("final_test_accuracy", acc, epochs, "test")
