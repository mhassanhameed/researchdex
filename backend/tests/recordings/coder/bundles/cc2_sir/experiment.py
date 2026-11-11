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

        def f(t, y):
            s, i, r = y
            new = beta * s * i / N
            return [-new, new - gamma * i, gamma * i]

        y0 = [N - cfg.initial_infected, float(cfg.initial_infected), 0.0]
        days = np.arange(0, cfg.duration_days + 1)
        sol = solve_ivp(f, (0, cfg.duration_days), y0, method=cfg.ode_solver.upper(), t_eval=days)
        S, I, R = sol.y
        for d in range(len(days)):
            ctx.log("susceptible", float(S[d]), d)
            ctx.log("infected", float(I[d]), d)
            ctx.log("recovered", float(R[d]), d)
        k = int(np.argmax(I))
        ctx.log("day_of_peak", float(days[k]), 0)
        ctx.log("peak_infected", float(I[k]), 0)
        ctx.log("attack_rate", float(100.0 * (N - S[-1]) / N), 0)
