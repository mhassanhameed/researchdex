import numpy as np
from pydantic import BaseModel
from scipy.integrate import solve_ivp


class Experiment:
    class Config(BaseModel):
        recovery_rate: float
        transmission_rate: float
        ode_solver: str
        days: int = 160
        initial_infected: float = 1
        population: int = 500

    def run(self, cfg, ctx):
        N = float(cfg.population)
        beta, gamma = cfg.transmission_rate, cfg.recovery_rate

        def f(t, y):
            s, i, r = y
            inf = beta * s * i / N
            return [-inf, inf - gamma * i, gamma * i]

        y0 = [N - cfg.initial_infected, float(cfg.initial_infected), 0.0]
        days = cfg.days
        t_eval = np.arange(0, days + 1, dtype=float)
        name = cfg.ode_solver.lower()
        method = {"rk45": "RK45", "rk23": "RK23", "dop853": "DOP853",
                  "radau": "Radau", "bdf": "BDF", "lsoda": "LSODA"}.get(name, cfg.ode_solver)
        sol = solve_ivp(f, (0, days), y0, method=method, t_eval=t_eval,
                        rtol=1e-6, atol=1e-8)
        S, I, R = sol.y
        for k, t in enumerate(sol.t):
            k = int(t)
            ctx.log("susceptible", float(S[k]), k)
            ctx.log("infected", float(I[k]), k)
            ctx.log("recovered", float(R[k]), k)
        pk = int(np.argmax(I))
        ctx.log("peak_infected", float(I[pk]), 0)
        ctx.log("day_of_peak", float(sol.t[pk]), 0)
        ctx.log("attack_rate", float((N - S[-1]) / N), 0)
