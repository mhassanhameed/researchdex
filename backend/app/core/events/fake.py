"""A scripted, fake pipeline run: realistic events with no real agents behind them.

Why it exists: the frontend (canvas, progress view, Fidelity UI, heatmap) can be
built and demoed *before* ingestion, the Coder and the Verifier are real. The script
tells the hero story from the brief: Attention is read, a spec is drafted, code is
written, the two implementations disagree, a repair round fixes it, all six layers
pass, a claim is reproduced and a heatmap is drawn.

PAYLOAD SHAPES ARE PROVISIONAL. They show the frontend what to expect; each
producing track replaces them with a typed payload contract as their agent becomes
real (logged in contracts/CHANGELOG.md).
"""

from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass, field
from typing import Any, Final, Protocol
from uuid import UUID

from app.contracts.events import AgentName, Event, EventIn, EventType

A = AgentName
T = EventType

TOKENS: Final[tuple[str, ...]] = ("the", "cat", "sat", "down")


class EventSink(Protocol):
    async def append(self, event: EventIn) -> Event: ...


@dataclass(frozen=True)
class ScriptStep:
    delay_s: float  # pause BEFORE this event, at speed 1.0
    agent: AgentName
    type: EventType
    payload: dict[str, Any] = field(default_factory=dict)


def attention_heatmap(size: int = len(TOKENS)) -> list[list[float]]:
    """A deterministic, plausible attention matrix: softmax over each row (rows sum to 1)."""
    matrix: list[list[float]] = []
    for i in range(size):
        scores = [math.cos(0.9 * (i - j)) * 2.0 + 0.3 * j for j in range(size)]
        peak = max(scores)
        exps = [math.exp(score - peak) for score in scores]
        total = sum(exps)
        matrix.append([round(value / total, 4) for value in exps])
    return matrix


def _layer(layer: int, name: str, *, passed: bool = True, detail: str = "") -> list[ScriptStep]:
    outcome = T.LAYER_PASSED if passed else T.LAYER_FAILED
    return [
        ScriptStep(0.3, A.VERIFIER, T.LAYER_STARTED, {"layer": layer, "name": name}),
        ScriptStep(0.4, A.VERIFIER, outcome, {"layer": layer, "name": name, "detail": detail}),
    ]


def build_fake_run_script() -> list[ScriptStep]:
    """The full scripted run (about 15 seconds at speed 1.0)."""
    tool = "scaled_dot_product_attention"
    return [
        # ---- ingestion
        ScriptStep(
            0.0,
            A.SYSTEM,
            T.PAPER_UPLOADED,
            {
                "filename": "attention_is_all_you_need.pdf",
                "title": "Attention Is All You Need",
                "pages": 15,
            },
        ),
        ScriptStep(
            0.4,
            A.SYSTEM,
            T.INGEST_PROGRESS,
            {"stage": "text", "done": 15, "total": 15, "message": "Read 15 pages"},
        ),
        ScriptStep(
            0.4,
            A.SYSTEM,
            T.INGEST_PROGRESS,
            {"stage": "equations", "done": 3, "total": 3, "message": "3 equations to LaTeX"},
        ),
        ScriptStep(
            0.3,
            A.SYSTEM,
            T.EVIDENCE_ADDED,
            {
                "key": "eq1",
                "type": "equation",
                "page": 4,
                "bbox": [146.0, 512.5, 465.3, 541.0],
                "content": r"\mathrm{Attention}(Q,K,V)=\mathrm{softmax}"
                r"\left(\frac{QK^\top}{\sqrt{d_k}}\right)V",
            },
        ),
        ScriptStep(
            0.3,
            A.SYSTEM,
            T.INGEST_PROGRESS,
            {"stage": "figures", "done": 2, "total": 2, "message": "2 figure cards"},
        ),
        ScriptStep(
            0.2,
            A.SYSTEM,
            T.COST_UPDATE,
            {"total_usd": 0.0184, "delta_usd": 0.0184, "model": "claude-sonnet-5-5"},
        ),
        # ---- method spec
        ScriptStep(
            0.4,
            A.ORCHESTRATOR,
            T.AGENT_STARTED,
            {"message": "Planning: extract Section 3.2, then generate and verify"},
        ),
        ScriptStep(
            0.3,
            A.ORCHESTRATOR,
            T.AGENT_MESSAGE,
            {"to": "extractor", "message": "Build the Method Spec for Section 3.2"},
        ),
        ScriptStep(0.2, A.EXTRACTOR, T.AGENT_STARTED, {"message": "Reading Section 3.2"}),
        ScriptStep(
            0.6,
            A.EXTRACTOR,
            T.AGENT_MESSAGE,
            {"message": "Found Eq. 1 (scaled dot-product attention) on page 4"},
        ),
        ScriptStep(
            0.5,
            A.EXTRACTOR,
            T.SPEC_DRAFTED,
            {
                "spec_version": 1,
                "name": "Scaled Dot-Product Attention",
                "steps": 5,
                "gaps": 1,
                "switches": ["scaling"],
                "claims": 1,
            },
        ),
        ScriptStep(
            0.2,
            A.EXTRACTOR,
            T.CLAIM_EXTRACTED,
            {
                "key": "c1",
                "type": "behavioural",
                "text": "Scaling keeps softmax out of the low-gradient region for large d_k",
            },
        ),
        ScriptStep(0.2, A.EXTRACTOR, T.AGENT_FINISHED, {"message": "Spec v1 ready"}),
        # ---- code generation
        ScriptStep(
            0.3, A.ORCHESTRATOR, T.AGENT_MESSAGE, {"to": "coder", "message": "Implement spec v1"}
        ),
        ScriptStep(0.2, A.CODER, T.AGENT_STARTED, {"message": "Writing NumPy implementation"}),
        ScriptStep(
            0.2, A.SHADOW, T.AGENT_STARTED, {"message": "Writing independent implementation"}
        ),
        ScriptStep(0.8, A.CODER, T.CODE_GENERATED, {"tool": tool, "lines": 38}),
        ScriptStep(0.3, A.SHADOW, T.SHADOW_GENERATED, {"tool": tool, "lines": 31}),
        ScriptStep(0.2, A.CODER, T.AGENT_FINISHED, {"message": "Tool written"}),
        ScriptStep(0.1, A.SHADOW, T.AGENT_FINISHED, {"message": "Shadow written"}),
        # ---- verification (with one disagreement and a repair round)
        ScriptStep(0.3, A.VERIFIER, T.AGENT_STARTED, {"message": "Running six layers"}),
        *_layer(1, "static_and_sandbox", detail="Runs in sandbox, signature matches"),
        *_layer(2, "contract_tests", detail="Output is n x d_v for 200 random shapes"),
        ScriptStep(0.3, A.VERIFIER, T.LAYER_STARTED, {"layer": 3, "name": "two_implementations"}),
        ScriptStep(
            0.5,
            A.VERIFIER,
            T.IMPLEMENTATIONS_DISAGREE,
            {"layer": 3, "max_abs_diff": 0.0312, "detail": "Shadow applies the mask after softmax"},
        ),
        ScriptStep(
            0.4,
            A.VERIFIER,
            T.REPAIR_ROUND,
            {
                "round": 1,
                "max_rounds": 5,
                "target": "shadow",
                "reason": "Mask must be applied to scores before softmax (Section 3.2.3)",
            },
        ),
        ScriptStep(0.6, A.SHADOW, T.SHADOW_GENERATED, {"tool": tool, "lines": 32, "revision": 2}),
        ScriptStep(
            0.4,
            A.VERIFIER,
            T.LAYER_PASSED,
            {
                "layer": 3,
                "name": "two_implementations",
                "detail": "Agree to 1e-6 on 500 random inputs",
            },
        ),
        *_layer(4, "reference_comparison", detail="Matches PyTorch scaled_dot_product_attention"),
        *_layer(
            5, "property_tests", detail="Every row of weights sums to 1 (Hypothesis, 300 cases)"
        ),
        ScriptStep(0.3, A.VERIFIER, T.LAYER_STARTED, {"layer": 6, "name": "claim_reproduction"}),
        ScriptStep(
            0.2,
            A.CLAIMS,
            T.EXPERIMENT_STARTED,
            {"claim": "c1", "design": "Softmax entropy vs d_k, with and without scaling"},
        ),
        ScriptStep(
            0.8,
            A.CLAIMS,
            T.CLAIM_VERDICT,
            {
                "claim": "c1",
                "verdict": "reproduced",
                "summary": "Without scaling, entropy collapses for d_k >= 128",
            },
        ),
        ScriptStep(
            0.2,
            A.VERIFIER,
            T.LAYER_PASSED,
            {"layer": 6, "name": "claim_reproduction", "detail": "1 of 1 claims reproduced"},
        ),
        ScriptStep(
            0.3,
            A.VERIFIER,
            T.FIDELITY_REPORT_READY,
            {
                "tool": tool,
                "score": 0.96,
                "confidence_label": "verified_against_reference",
                "layers": {str(n): "passed" for n in range(1, 7)},
            },
        ),
        ScriptStep(0.1, A.VERIFIER, T.AGENT_FINISHED, {"message": "Verified against reference"}),
        ScriptStep(
            0.2,
            A.SYSTEM,
            T.COST_UPDATE,
            {"total_usd": 0.0731, "delta_usd": 0.0547, "model": "claude-sonnet-5-5"},
        ),
        # ---- a playground run with chart data
        ScriptStep(
            0.4,
            A.RUNNER,
            T.RUN_STARTED,
            {"tool": tool, "parameters": {"n": 4, "d_k": 64, "scaling": True}},
        ),
        ScriptStep(
            0.4,
            A.RUNNER,
            T.TRACE_DATA,
            {
                "renderer": "heatmap",
                "title": "Attention weights",
                "x_labels": list(TOKENS),
                "y_labels": list(TOKENS),
                "values": attention_heatmap(),
            },
        ),
        ScriptStep(0.2, A.RUNNER, T.RUN_FINISHED, {"tool": tool, "duration_ms": 412}),
        ScriptStep(
            0.2,
            A.ORCHESTRATOR,
            T.AGENT_FINISHED,
            {"message": "Attention is verified and ready to explore"},
        ),
    ]


async def play_fake_run(
    sink: EventSink, run_id: UUID, paper_id: UUID, *, speed: float = 1.0
) -> int:
    """Append every scripted event to `sink`, pausing between them. Returns the count."""
    if speed <= 0:
        raise ValueError("speed must be positive")
    script = build_fake_run_script()
    for step in script:
        if step.delay_s:
            await asyncio.sleep(step.delay_s / speed)
        await sink.append(
            EventIn(
                run_id=run_id,
                paper_id=paper_id,
                agent=step.agent,
                type=step.type,
                payload=step.payload,
            )
        )
    return len(script)
