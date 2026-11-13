import math
import numpy as np
import torch
from torch import nn
from pydantic import BaseModel
from sklearn.datasets import load_digits


class Experiment:
    class Config(BaseModel):
        test_fraction: float = 0.2
        scheme: str
        hidden_layers: int = 1
        hidden_units: int
        batch_size: int = 64
        epochs: int = 40
        l2_penalty: float = 0.0001
        learning_rate: float
        optimizer: str = "Adam"

    def run(self, cfg, ctx):
        seed = int(ctx.seed)
        np.random.seed(seed)
        torch.manual_seed(seed)
        rng = np.random.RandomState(seed)
        if cfg.scheme not in ("glorot_normal", "glorot_uniform", "kaiming_normal",
                              "kaiming_uniform", "pytorch_default"):
            raise ValueError("unknown scheme " + cfg.scheme)
        if cfg.optimizer != "Adam":
            raise ValueError("only Adam supported")
        X, y = load_digits(return_X_y=True)
        n = len(X)
        perm = rng.permutation(n)
        nt = int(round(n * cfg.test_fraction))
        te, tr = perm[:nt], perm[nt:]
        Xtr, Xte, ytr, yte = X[tr], X[te], y[tr], y[te]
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
        ytr_t = torch.tensor(ytr, dtype=torch.long)
        yte_t = torch.tensor(yte, dtype=torch.long)

        layers = []
        d = Xtr.shape[1]
        for _ in range(cfg.hidden_layers):
            layers += [nn.Linear(d, cfg.hidden_units), nn.ReLU()]
            d = cfg.hidden_units
        layers.append(nn.Linear(d, 10))
        model = nn.Sequential(*layers)
        for m in model:
            if not isinstance(m, nn.Linear):
                continue
            fi, fo = m.in_features, m.out_features
            s = cfg.scheme
            if s == "glorot_normal":
                nn.init.normal_(m.weight, 0.0, math.sqrt(2.0 / (fi + fo)))
                nn.init.zeros_(m.bias)
            elif s == "glorot_uniform":
                b = math.sqrt(6.0 / (fi + fo))
                nn.init.uniform_(m.weight, -b, b)
                nn.init.uniform_(m.bias, -b, b)
            elif s == "kaiming_normal":
                nn.init.normal_(m.weight, 0.0, math.sqrt(2.0 / fi))
                nn.init.zeros_(m.bias)
            elif s == "kaiming_uniform":
                b = math.sqrt(6.0 / fi)
                nn.init.uniform_(m.weight, -b, b)
                nn.init.zeros_(m.bias)
        opt = torch.optim.Adam(model.parameters(), lr=cfg.learning_rate)
        lossf = nn.CrossEntropyLoss()
        g = torch.Generator().manual_seed(seed)
        N = Xtr.shape[0]
        acc = 0.0
        for ep in range(epochs):
            if ctx.should_stop():
                break
            model.train()
            p = torch.randperm(N, generator=g)
            tot = 0.0
            for i in range(0, N, cfg.batch_size):
                idx = p[i:i + cfg.batch_size]
                out = model(Xtr[idx])
                loss = lossf(out, ytr_t[idx])
                l2 = sum((m.weight ** 2).sum() for m in model if isinstance(m, nn.Linear))
                loss = loss + 0.5 * cfg.l2_penalty * l2
                opt.zero_grad()
                loss.backward()
                opt.step()
                tot += loss.item() * len(idx)
            model.eval()
            with torch.no_grad():
                acc = (model(Xte).argmax(1) == yte_t).float().mean().item() * 100.0
            ctx.log("loss", tot / N, ep, "train")
            ctx.log("test_accuracy", acc, ep, "test")
        ctx.log("final_test_accuracy", acc, max(epochs - 1, 0), "test")
