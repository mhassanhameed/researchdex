import numpy as np
from pydantic import BaseModel
from scipy.integrate import solve_ivp


class Experiment:
    class Config(BaseModel):
        recovery_rate: float
        transmission_rate: float
        duration_days: int = 160
        initial_infected: int = 5
        ode_solver: str
        population: int = 1000

    def run(self, cfg, ctx) -> None:
        N = float(cfg.population)
        b, g = cfg.transmission_rate, cfg.recovery_rate

        def f(t, y):
            S, I, R = y
            new = b * S * I / N
            return [-new, new - g * I, g * I]

        method = {"rk45": "RK45"}.get(cfg.ode_solver.lower(), cfg.ode_solver)
        y0 = [N - cfg.initial_infected, float(cfg.initial_infected), 0.0]
        days = np.arange(0, cfg.duration_days + 1)
        sol = solve_ivp(f, (0, cfg.duration_days), y0, method=method,
                        t_eval=days, rtol=1e-8, atol=1e-10)
        S, I, R = sol.y
        for d in days:
            i = int(d)
            ctx.log("susceptible", float(S[i]), i, "eval")
            ctx.log("infected", float(I[i]), i, "eval")
            ctx.log("removed", float(R[i]), i, "eval")
        ctx.log("peak_infected", float(I.max()), 0, "eval")
        ctx.log("day_of_peak", float(days[int(np.argmax(I))]), 0, "eval")
        ctx.log("attack_rate_percent", float(100.0 * (N - S[-1]) / N), 0, "eval")
