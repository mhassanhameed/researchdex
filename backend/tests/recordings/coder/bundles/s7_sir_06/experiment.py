import numpy as np
from pydantic import BaseModel
from scipy.integrate import solve_ivp


class Experiment:
    class Config(BaseModel):
        duration_days: int = 100
        initial_infected: float = 2
        initial_removed: float = 0
        ode_solver: str
        population: float = 5000
        recovery_rate: float
        transmission_rate: float

    def run(self, cfg, ctx):
        N = cfg.population
        beta, gamma = cfg.transmission_rate, cfg.recovery_rate
        y0 = [N - cfg.initial_infected - cfg.initial_removed, cfg.initial_infected, cfg.initial_removed]

        def f(t, y):
            S, I, R = y
            inf = beta * S * I / N
            return [-inf, inf - gamma * I, gamma * I]

        days = np.arange(0, cfg.duration_days + 1)
        names = {"rk45": "RK45", "lsoda": "LSODA", "dop853": "DOP853", "radau": "Radau", "bdf": "BDF", "rk23": "RK23"}
        key = cfg.ode_solver.lower()
        if key not in names:
            raise ValueError("unsupported ode_solver")
        sol = solve_ivp(f, (0, cfg.duration_days), y0, method=names[key], t_eval=days, rtol=1e-6, atol=1e-8)
        Y = sol.y.T
        S, I, R = Y[:, 0], Y[:, 1], Y[:, 2]
        for d in days:
            ctx.log("susceptible", float(S[d]), int(d), "eval")
            ctx.log("infected", float(I[d]), int(d), "eval")
            ctx.log("removed", float(R[d]), int(d), "eval")
        k = int(np.argmax(I))
        ctx.log("day_of_peak", float(days[k]), 0, "eval")
        ctx.log("peak_infected", float(I[k]), 0, "eval")
        ctx.log("attack_rate", float(100.0 * (N - S[-1]) / N), 0, "eval")
        ctx.log("loss", float(np.abs(S + I + R - N).max()), 0, "train")
