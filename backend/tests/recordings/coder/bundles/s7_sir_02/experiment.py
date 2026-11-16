import numpy as np
from pydantic import BaseModel
from scipy.integrate import solve_ivp

_METHODS = {"rk45": "RK45", "rk23": "RK23", "dop853": "DOP853",
            "radau": "Radau", "bdf": "BDF", "lsoda": "LSODA"}


class Experiment:
    class Config(BaseModel):
        duration_days: int = 120
        initial_infected: int = 1
        ode_solver: str
        population: int = 1000
        recovery_rate: float
        transmission_rate: float

    def run(self, cfg, ctx):
        n = float(cfg.population)
        i0 = float(cfg.initial_infected)
        beta, gamma = cfg.transmission_rate, cfg.recovery_rate

        def rhs(t, y):
            s, i, r = y
            inf = beta * s * i / n
            return [-inf, inf - gamma * i, gamma * i]

        key = "".join(c for c in str(cfg.ode_solver).lower() if c.isalnum())
        # unrecognised names (e.g. "scipy_default") fall back to scipy's default RK45
        method = _METHODS.get(key, "RK45")
        days = np.arange(0, cfg.duration_days + 1, dtype=float)
        sol = solve_ivp(rhs, (0.0, float(cfg.duration_days)), [n - i0, i0, 0.0],
                        method=method, t_eval=days, rtol=1e-8, atol=1e-8)
        s, i, r = sol.y
        for d in range(len(sol.t)):
            ctx.log("susceptible", float(s[d]), d, "sim")
            ctx.log("infected", float(i[d]), d, "sim")
            ctx.log("removed", float(r[d]), d, "sim")
        k = int(np.argmax(i))
        ctx.log("day_of_peak", float(sol.t[k]), 0, "sim")
        ctx.log("peak_infected", float(i[k]), 0, "sim")
        ctx.log("attack_rate", float((n - s[-1]) / n * 100.0), 0, "sim")
