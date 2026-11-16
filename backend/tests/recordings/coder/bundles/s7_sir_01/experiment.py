import numpy as np
from pydantic import BaseModel
from scipy.integrate import solve_ivp


class Experiment:
    class Config(BaseModel):
        recovery_rate: float
        transmission_rate: float
        duration_days: int = 100
        initial_infected: int = 2
        ode_solver: str
        population: int = 5000

    def run(self, cfg, ctx):
        N = float(cfg.population)
        beta = cfg.transmission_rate
        gamma = cfg.recovery_rate

        def f(t, y):
            s, i, r = y
            new = beta * s * i / N
            return [-new, new - gamma * i, gamma * i]

        method = {"rk45": "RK45"}.get(cfg.ode_solver.lower(), cfg.ode_solver)
        y0 = [N - cfg.initial_infected, float(cfg.initial_infected), 0.0]
        T = float(cfg.duration_days)
        t_eval = np.linspace(0, T, int(round(T * 10)) + 1)
        sol = solve_ivp(f, (0, T), y0, method=method, t_eval=t_eval,
                        rtol=1e-8, atol=1e-8)
        S, I, R = sol.y
        for d in range(int(T) + 1):
            k = d * 10
            ctx.log("susceptible", float(S[k]), d)
            ctx.log("infected", float(I[k]), d)
            ctx.log("recovered", float(R[k]), d)
        k = int(np.argmax(I))
        ctx.log("peak_infected", float(I[k]), 0)
        ctx.log("day_of_peak", float(sol.t[k]), 0)
        ctx.log("attack_rate_percent", float((N - S[-1]) / N * 100.0), 0)
