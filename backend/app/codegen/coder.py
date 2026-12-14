"""The Coder tool loop with the L0 repair loop (blueprint §8, §13).

The model writes files and asks for smoke runs; code does everything else:
- Every write goes through `Bundle.write` (flat names in the bundle directory only).
- Every smoke run checks the sources and experiments.json first, then runs each experiment at L0
  through a ComputeBackend, never in this process.
- At most `max_repairs` failed smoke runs follow the first. Then the implementation has failed.
- When the model stops, the bundle is checked and smoke-tested again, for real, even after a
  replay. A recorded "PASS" is never trusted.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Final

from app.codegen.bundle import Bundle, BundleError, ExperimentsFile, check_sources, load_experiments
from app.compute.smoke import RunOutcome, summary
from app.core.llm.conversation import AssistantTurn, Conversation
from app.core.logging import get_logger

log = get_logger(__name__)

MAX_REPAIRS: Final = 4
MAX_TURNS: Final = 12
MAX_RESULT_CHARS: Final = 6000

# Runs every experiment at L0 and returns (outcome, problems) per experiment, or a refusal that
# stops the loop (for example, a package that needs approval).
SmokeRunner = Callable[
    [Bundle, ExperimentsFile], Awaitable[list[tuple[RunOutcome, list[str]]] | str]
]


@dataclass
class CoderResult:
    ok: bool
    reason: str
    repair_rounds: int
    turns: int
    cost_usd: Decimal
    replayed: bool
    conversation_key: str
    experiments: ExperimentsFile | None = None
    smoke: list[tuple[RunOutcome, list[str]]] = field(default_factory=list)
    needs_approval: str | None = None


class Coder:
    def __init__(
        self,
        conversation: Conversation,
        bundle: Bundle,
        smoke: SmokeRunner,
        *,
        target_refs: set[str],
        datasets: set[str],
        required: set[str] | None = None,
        ledger: dict[str, tuple[Any, ...]] | None = None,
        max_repairs: int = MAX_REPAIRS,
        max_turns: int = MAX_TURNS,
        on_round: Callable[[int, str], Awaitable[None]] | None = None,
        strict: bool = False,
    ) -> None:
        self._conversation = conversation
        self._bundle = bundle
        self._smoke = smoke
        self._target_refs = target_refs
        self._datasets = datasets
        self._required = required or set()
        self._ledger = ledger
        self._max_repairs = max_repairs
        self._max_turns = max_turns
        self._on_round = on_round
        # Selected-targets scope: required fields only when read, no experiment without a
        # confirmed target, and zero experiments allowed when nothing can run.
        self._strict = strict
        self._failed_smokes = 0
        self._last: dict[str, RunOutcome] = {}
        self._result_round = 0
        self._needs_approval: str | None = None

    @property
    def repair_rounds(self) -> int:
        """Fixes attempted after a failed smoke run (each failure is answered by one repair)."""
        return min(self._failed_smokes, self._max_repairs)

    async def run(self) -> CoderResult:
        turn = await self._conversation.next()
        turns = 1
        while True:
            if turn.stop_reason == "max_tokens":
                return self._result(False, "the model's turn was cut off", turns)
            calls = turn.tool_calls
            if not calls:
                break
            if turns >= self._max_turns:
                return self._result(
                    False, f"no passing bundle within {self._max_turns} turns", turns
                )
            results = [await self._execute(call) for call in calls]
            self._result_round += 1
            if self._needs_approval:
                return self._result(False, "a requirement needs approval", turns)
            if self._failed_smokes >= self._max_repairs + 1:  # first attempt + repairs
                return self._result(
                    False, f"L0 still failing after {self._max_repairs} repair rounds", turns
                )
            turn = await self._conversation.next(results)
            turns += 1
        return await self._final_check(turns)

    async def _final_check(self, turns: int) -> CoderResult:
        problems, experiments = self._static_problems()
        if problems or experiments is None:
            return self._result(False, "; ".join(problems)[:2000] or "no experiments", turns)
        verdicts = await self._smoke(self._bundle, experiments)
        if isinstance(verdicts, str):
            self._needs_approval = verdicts
            return self._result(False, "a requirement needs approval", turns)
        failing = [summary(outcome, issues) for outcome, issues in verdicts if issues]
        if failing:
            return self._result(
                False, "final L0 check failed: " + " | ".join(failing)[:2000], turns, verdicts
            )
        return self._result(True, "L0 passed", turns, verdicts, experiments)

    def _static_problems(self) -> tuple[list[str], ExperimentsFile | None]:
        problems = check_sources(self._bundle, self._required, strict=self._strict)
        experiments, more = load_experiments(
            self._bundle,
            target_refs=self._target_refs,
            datasets=self._datasets,
            ledger=self._ledger,
            strict=self._strict,
        )
        return problems + more, experiments

    async def _execute(self, call: dict[str, Any]) -> dict[str, Any]:
        name = call.get("name")
        arguments = call.get("input") or {}
        is_error = False
        try:
            if name == "write_file":
                content = self._bundle.write(
                    str(arguments.get("path", "")), str(arguments.get("content", ""))
                )
            elif name == "run_smoke":
                content, is_error = await self._run_smoke(call)
            elif name == "read_log":
                content = self._read_log(str(arguments.get("key", "")))
            else:
                content, is_error = f"unknown tool {name!r}", True
        except BundleError as error:
            content, is_error = str(error), True
        return {
            "type": "tool_result",
            "tool_use_id": call["id"],
            "content": content[:MAX_RESULT_CHARS],
            "is_error": is_error,
        }

    async def _run_smoke(self, call: dict[str, Any]) -> tuple[str, bool]:
        recorded = self._conversation.recorded_result(self._result_round)
        if recorded is not None:
            # A replayed turn re-applies the writes but trusts no recorded run: the recorded answer
            # lets the conversation continue, and the final check runs L0 for real.
            match = next((r for r in recorded if r.get("tool_use_id") == call["id"]), None)
            if match is None:
                raise BundleError("the recorded conversation has no result for this smoke run")
            failed = bool(match.get("is_error"))
            self._failed_smokes += int(failed)
            return str(match.get("content", "")), failed
        problems, experiments = self._static_problems()
        if problems or experiments is None:
            self._failed_smokes += 1
            await self._notify(f"static checks failed: {(problems or ['no experiments'])[0][:200]}")
            return "FAIL before running:\n" + "\n".join(f"- {p}" for p in problems), True
        verdicts = await self._smoke(self._bundle, experiments)
        if isinstance(verdicts, str):
            self._needs_approval = verdicts
            return f"STOPPED: {verdicts}", True
        self._last = {outcome.key: outcome for outcome, _ in verdicts}
        failed = any(issues for _, issues in verdicts)
        self._failed_smokes += int(failed)
        await self._notify("L0 failed" if failed else "L0 passed")
        text = "\n".join(summary(outcome, issues) for outcome, issues in verdicts)
        return ("FAIL\n" if failed else "PASS\n") + text, failed

    def _read_log(self, key: str) -> str:
        outcome = self._last.get(key)
        if outcome is None:
            return f"no smoke run of {key!r} yet"
        return outcome.log.decode(errors="replace")[-4000:] or "(empty)"

    async def _notify(self, detail: str) -> None:
        if self._on_round is not None:
            await self._on_round(self._failed_smokes, detail)

    def _result(
        self,
        ok: bool,
        reason: str,
        turns: int,
        smoke: list[tuple[RunOutcome, list[str]]] | None = None,
        experiments: ExperimentsFile | None = None,
    ) -> CoderResult:
        return CoderResult(
            ok=ok,
            reason=reason,
            repair_rounds=self.repair_rounds,
            turns=turns,
            cost_usd=self._conversation.spent,
            replayed=self._conversation.fully_replayed,
            conversation_key=self._conversation.key,
            experiments=experiments,
            smoke=smoke or [],
            needs_approval=self._needs_approval,
        )


def last_text(turn: AssistantTurn) -> str:
    return turn.text
