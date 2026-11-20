"""The Extractor worker: PDF to checked Profile, Method Spec, Ledger and Targets (blueprint §8)."""

from __future__ import annotations

import asyncio
from typing import Final
from uuid import UUID

from app.contracts.extraction import CheckedExtraction, ExtractionProposal
from app.contracts.parsed import ParsedPaper
from app.core.llm import LlmGateway, LlmRequest, LlmResult
from app.core.logging import get_logger
from app.ingest.verify import PageIndex, build_page_index
from app.spec.checks import check_proposal

logger = get_logger(__name__)

MAX_RETRIES: Final = 2
_MAX_REJECTED_SHARE: Final = 0.25
_MAX_FEEDBACK_ITEMS: Final = 20

SYSTEM: Final = """\
You extract the method of a computational research paper for a reproduction study.
Report only what the paper supports. Code will check every quote against the PDF, and anything
that fails is discarded, so never paraphrase inside a quote.

Quotes: copy one continuous passage word for word from the cited page, with at least 10 characters.
The page number is the 1-based PDF page shown in the page markers.

Parameter labels:
- STATED: the paper gives this exact value for the experiments it reports, and the value appears
  inside the quote.
- DEFAULTED: not in the paper, but a framework default or established convention. Name the source.
- ASSUMED: anything else. If the paper does not give a value, leave value empty, use ASSUMED and
  say so in the rationale.

A value offered as a general recommendation, or a range searched over, is not STATED as the value
used in an experiment. If a paper says hyperparameters were tuned or searched without giving the
result, the value is empty and ASSUMED, with inferable true.

Write values plainly, for example 0.001, 64 or Adam. Use an empty string for anything not given.

Name parameters as dotted paths, for example: optimization.learning_rate, optimization.batch_size,
optimization.epochs, optimization.optimizer, model.hidden_units, dataset.train_size,
evaluation.seeds, simulation.population.

Targets are the results the paper reports. Use scalar for numbers, curve for plots with figure_ref
set to its name, ordering for comparisons, trend for predicates over a curve, and qualitative for
anything no number can test. Mark as primary only the headline claims."""

INSTRUCTIONS: Final = """\
Extract the Reproducibility Profile, the Method Spec, every parameter needed to re-run the
experiments (including important ones the paper leaves out) and the reported Targets."""


# Stage 7 (recall fix, U-S6-5 decision): a scope the owner approved before any result focuses
# extraction on what the scoped runs need. Stage 6's CC4 extraction listed five headline targets
# and missed Table 6's ResNet-20 row and the CIFAR-10 schedule on p. 7, which then had to be added
# by hand. The scope is the owner's text (not the paper's), so it sits in the instructions; an
# unscoped Study's request is byte-for-byte what it was, so every earlier recording still replays.
# This text is attempt 2 of three recorded on CC4 (Stage 7 Slice 0). It was chosen after seeing
# all three outputs on that one paper, so CC4 is not a held-out measure of recall (E-run in the
# Stage 7 plan). Attempts 1 and 3 stay in the recordings as evidence; they no longer replay.
SCOPE_INSTRUCTIONS: Final = """The owner approved this run scope before any result was produced:
<approved_scope>
{scope}
</approved_scope>
Extract the paper's headline targets as usual, including those outside the scope. In addition,
for the experiments inside the scope:
- report every number the paper gives for them as its own scalar target: one target per table
  row (or cell) in scope, with a quote copied from that row, and the metric and split it reports;
- report every setting those experiments need to be re-run, from whichever section states it (a
  paper often describes the setup of one dataset in its own section, apart from the main
  method). Name each path so that it says which experiment it belongs to when settings differ
  between experiments, for example optimization.cifar10.learning_rate;
- for each of these settings, quote the whole sentence that states it, not a fragment, so the
  value is inside the quote. When the value is not a single number (a schedule, an augmentation,
  a preprocessing step), write the value in the paper's own words, copied from that quote.
  Code checks that the value appears in the quote; a paraphrase is labelled ASSUMED."""


def instructions_for(scope: str | None) -> str:
    if not scope:
        return INSTRUCTIONS
    return INSTRUCTIONS + "\n\n" + SCOPE_INSTRUCTIONS.format(scope=scope.strip())


def paper_text(paper: ParsedPaper) -> str:
    return "\n\n".join(f"=== PAGE {page.number} ===\n{page.text}" for page in paper.pages)


def extraction_request(
    pdf: bytes,
    paper: ParsedPaper,
    *,
    study_id: UUID | None = None,
    paper_id: UUID | None = None,
    feedback: str | None = None,
    scope: str | None = None,
) -> LlmRequest[ExtractionProposal]:
    return LlmRequest(
        purpose="extraction",
        system=SYSTEM,
        instructions=instructions_for(scope),
        schema=ExtractionProposal,
        pdf=pdf,
        paper_text=paper_text(paper),
        feedback=feedback,
        study_id=study_id,
        paper_id=paper_id,
    )


def _total_quotes(proposal: ExtractionProposal) -> int:
    spec = proposal.method_spec
    items = [
        spec.objective,
        *spec.datasets,
        spec.model,
        spec.objective_fn,
        spec.optimization,
        spec.evaluation,
        *spec.experiments,
        spec.initialization,
        spec.environment,
    ]
    return (
        sum(len(item.evidence) for item in items)
        + sum(len(parameter.evidence) for parameter in proposal.parameters)
        + sum(len(target.evidence) for target in proposal.targets)
        + len(proposal.profile.evidence)
    )


def _needs_retry(proposal: ExtractionProposal, checked: CheckedExtraction) -> bool:
    total = _total_quotes(proposal)
    return total > 0 and len(checked.rejected_quotes) / total > _MAX_REJECTED_SHARE


def _feedback(checked: CheckedExtraction) -> str:
    """Rejected quotes, sent back by the gateway inside a delimited data block."""
    return "\n".join(
        f"- page {item.page}, {item.used_by}: {item.reason}: {item.quote!r}"
        for item in checked.rejected_quotes[:_MAX_FEEDBACK_ITEMS]
    )


def _page_indexes(paper: ParsedPaper) -> dict[int, PageIndex]:
    return {page.number: build_page_index(page) for page in paper.pages}


async def extract(
    gateway: LlmGateway,
    pdf: bytes,
    paper: ParsedPaper,
    *,
    paper_id: UUID,
    study_id: UUID | None = None,
    max_retries: int = MAX_RETRIES,
    scope: str | None = None,
) -> tuple[CheckedExtraction, LlmResult[ExtractionProposal]]:
    """Call the model, check its answer, and retry with feedback if too many quotes fail."""
    pages = await asyncio.to_thread(_page_indexes, paper)
    feedback = None
    attempt = 0
    while True:
        request = extraction_request(
            pdf, paper, study_id=study_id, paper_id=paper_id, feedback=feedback, scope=scope
        )
        result = await gateway.call(request)
        checked = await asyncio.to_thread(
            check_proposal,
            result.output,
            pages,
            paper_id=paper_id,
            tables={page.number: page.tables for page in paper.pages},
        )
        if attempt >= max_retries or not _needs_retry(result.output, checked):
            logger.info(
                "extraction_checked",
                attempts=attempt + 1,
                evidence=len(checked.evidence),
                rejected=len(checked.rejected_quotes),
                dropped_targets=len(checked.dropped_targets),
            )
            return checked, result
        attempt += 1
        feedback = _feedback(checked)
