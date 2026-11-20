import numpy as np
from pydantic import BaseModel
from scipy.integrate import solve_ivp


class Experiment:
    class Config(BaseModel):
        recovery_rate: float
        transmission_rate: float
        ode_solver: str
        duration_days: int = 160
        initial_infected: int = 5
        population: int = 1000

    def run(self, cfg, ctx):
        N = float(cfg.population)
        beta = cfg.transmission_rate
        gamma = cfg.recovery_rate
        methods = {"rk45": "RK45", "rk23": "RK23", "dop853": "DOP853",
                   "radau": "Radau", "bdf": "BDF", "lsoda": "LSODA"}
        method = methods.get(cfg.ode_solver.lower(), cfg.ode_solver)

        def f(t, y):
            s, i, r = y
            inf = beta * s * i / N
            return [-inf, inf - gamma * i, gamma * i]

        days = cfg.duration_days
        if ctx.fidelity == "L0":
            days = min(days, 40)
        y0 = [N - cfg.initial_infected, float(cfg.initial_infected), 0.0]
        t_eval = np.arange(0, days + 1, 1.0)
        sol = solve_ivp(f, (0, days), y0, method=method, t_eval=t_eval,
                        rtol=1e-6, atol=1e-8)
        S, I, R = sol.y
        for k, t in enumerate(sol.t):
            ctx.log("susceptible", float(S[k]), int(t), "eval")
            ctx.log("infected", float(I[k]), int(t), "eval")
            ctx.log("recovered", float(R[k]), int(t), "eval")
            ctx.log("log10_infected", float(np.log10(max(I[k], 1e-12))), int(t), "eval")
        # conservation residual as the (non-training) "loss" for the simulation
        ctx.log("loss", float(abs(S[-1] + I[-1] + R[-1] - N)), 0, "train")
        ctx.log("peak_infected", float(I.max()), 0, "eval")
        ctx.log("day_of_peak", float(sol.t[int(np.argmax(I))]), 0, "eval")
        ctx.log("attack_rate_percent", float((N - S[-1]) / N * 100.0), 0, "eval")
