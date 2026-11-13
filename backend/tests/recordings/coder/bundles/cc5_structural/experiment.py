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
        beta, gamma = cfg.transmission_rate, cfg.recovery_rate

        def f(t, y):
            s, i, r = y
            new = beta * s * i / N
            return [-new, new - gamma * i, gamma * i]

        method = {"rk45": "RK45"}.get(cfg.ode_solver.lower(), cfg.ode_solver)
        y0 = [N - cfg.initial_infected, float(cfg.initial_infected), 0.0]
        days = np.arange(0, cfg.duration_days + 1)
        sol = solve_ivp(f, (0, cfg.duration_days), y0, method=method,
                        t_eval=days, rtol=1e-6, atol=1e-8)
        S, I, R = sol.y
        for d in range(len(days)):
            ctx.log("susceptible", float(S[d]), d, "sim")
            ctx.log("infected", float(I[d]), d, "sim")
            ctx.log("removed", float(R[d]), d, "sim")
        k = int(np.argmax(I))
        ctx.log("peak_infected", float(I[k]), 0, "sim")
        ctx.log("day_of_peak", float(days[k]), 0, "sim")
        ctx.log("attack_rate", float((N - S[-1]) / N * 100.0), 0, "sim")
