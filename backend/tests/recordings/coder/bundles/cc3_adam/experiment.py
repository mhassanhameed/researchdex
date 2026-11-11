import gzip
import numpy as np
import scipy.sparse as sp
from pydantic import BaseModel


def _read_idx(path):
    op = gzip.open if str(path).endswith(".gz") else open
    with op(path, "rb") as f:
        raw = f.read()
    nd = raw[3]
    dims = [int.from_bytes(raw[4 + 4 * i:8 + 4 * i], "big") for i in range(nd)]
    return np.frombuffer(raw, dtype=np.uint8, offset=4 + 4 * nd).reshape(dims)


def _find(d, key):
    for p in sorted(d.rglob("*")):
        if p.is_file() and key in p.name and "idx" in p.name + "ubyte":
            return p
    raise FileNotFoundError(key + " in " + str([str(p) for p in d.rglob('*')]))


def load_mnist(ctx):
    d = ctx.dataset("mnist")
    xtr = _read_idx(_find(d, "train-images"))
    ytr = _read_idx(_find(d, "train-labels"))
    X = sp.csr_matrix(xtr.reshape(len(xtr), -1).astype(np.float32) / 255.0)
    return X, ytr.astype(np.int64), 10


def load_imdb(ctx):
    d = ctx.dataset("imdb")
    z = np.load(d / "imdb.npz", allow_pickle=True)
    xs, y = z["x_train"], z["y_train"]
    rows, cols = [], []
    for i, seq in enumerate(xs):
        w = np.unique(np.asarray(seq, dtype=np.int64))
        w = w[(w >= 3) & (w < 10000)]
        rows.append(np.full(len(w), i))
        cols.append(w)
    r = np.concatenate(rows)
    c = np.concatenate(cols)
    X = sp.csr_matrix((np.ones(len(r), dtype=np.float32), (r, c)), shape=(len(xs), 10000))
    return X, np.asarray(y, dtype=np.int64), 2


def softmax(z):
    z = z - z.max(1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(1, keepdims=True)


class Experiment:
    class Config(BaseModel):
        dataset: str = "mnist"
        optimizer: str = "adam"
        batch_size: int = 128
        beta1: float
        beta2: float
        epochs: int
        epsilon: float
        learning_rate: float
        lr_decay: str = "alpha_t = alpha/sqrt(t)"
        nesterov_momentum: float
        dropout_bow: float = 0.5
        dropout_other: float
        l2_weight_decay: float

    def run(self, cfg, ctx):
        rng = np.random.RandomState(ctx.seed)
        if cfg.dataset == "mnist":
            X, y, K = load_mnist(ctx)
            p_drop = 0.0
        else:
            X, y, K = load_imdb(ctx)
            p_drop = cfg.dropout_bow
        epochs = cfg.epochs
        if ctx.fidelity == "L0":
            X, y = X[:1000], y[:1000]
            epochs = 1
        N, D = X.shape
        W = np.zeros((D, K), dtype=np.float64)
        b = np.zeros(K, dtype=np.float64)
        P = [W, b]
        m = [np.zeros_like(p) for p in P]
        v = [np.zeros_like(p) for p in P]
        t = 0
        lam = cfg.l2_weight_decay
        Y1 = np.eye(K)[y]

        def full_cost():
            tot = 0.0
            for i in range(0, N, 2000):
                z = X[i:i + 2000] @ W + b
                pr = softmax(z)
                tot -= np.log(pr[np.arange(pr.shape[0]), y[i:i + 2000]] + 1e-12).sum()
            return tot / N + 0.5 * lam * float((W ** 2).sum())

        ctx.log("loss", full_cost(), 0, "train")
        step = 0
        for ep in range(1, epochs + 1):
            perm = rng.permutation(N)
            for i in range(0, N, cfg.batch_size):
                idx = perm[i:i + cfg.batch_size]
                xb = X[idx].toarray().astype(np.float64)
                if p_drop > 0:
                    mask = (rng.rand(*xb.shape) >= p_drop) / (1.0 - p_drop)
                    xb = xb * mask
                pr = softmax(xb @ W + b)
                gz = (pr - Y1[idx]) / len(idx)
                gW = xb.T @ gz + lam * W
                gb = gz.sum(0)
                g = [gW, gb]
                t += 1
                lr = cfg.learning_rate / np.sqrt(t)
                for k in range(2):
                    if cfg.optimizer == "adam":
                        m[k] = cfg.beta1 * m[k] + (1 - cfg.beta1) * g[k]
                        v[k] = cfg.beta2 * v[k] + (1 - cfg.beta2) * g[k] ** 2
                        mh = m[k] / (1 - cfg.beta1 ** t)
                        vh = v[k] / (1 - cfg.beta2 ** t)
                        P[k] -= lr * mh / (np.sqrt(vh) + cfg.epsilon)
                    elif cfg.optimizer == "adagrad":
                        v[k] += g[k] ** 2
                        P[k] -= lr * g[k] / (np.sqrt(v[k]) + cfg.epsilon)
                    else:  # nesterov SGD
                        mu = cfg.nesterov_momentum
                        prev = m[k]
                        m[k] = mu * m[k] - lr * g[k]
                        P[k] += -mu * prev + (1 + mu) * m[k]
                if ctx.should_stop():
                    break
            ctx.log("loss", full_cost(), ep, "train")
            if ctx.should_stop():
                break
