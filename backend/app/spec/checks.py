"""Turn a model's proposal into what the system may rely on (blueprint §4.1, §4.3).

Models propose, code verifies. A label can only stay the same or get weaker here, except DERIVED,
which only this module computes. Nothing the model says about a value is kept as STATED unless
its quote was found on the cited page and contains that value.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Final
from uuid import NAMESPACE_URL, UUID, uuid5

from app.compute.datasets import prepared_in
from app.contracts.extraction import (
    CheckedExtraction,
    DataAvailability,
    ExtractedTarget,
    ExtractionProposal,
    LedgerEntry,
    MethodSpec,
    ParameterValue,
    ProposedEvidence,
    ProposedParameter,
    ProposedSpecItem,
    ProposedTarget,
    ProvenanceLabel,
    RejectedQuote,
    ReproducibilityProfile,
    SpecItem,
    TargetKind,
    VerifiedQuote,
)
from app.contracts.parsed import ParsedTable
from app.ingest.verify import (
    PageIndex,
    complete_sentence,
    find_number,
    initial_binds,
    name_terms,
    normalise,
    number_is_about,
    numbers_in,
    phrase_binds,
    printed_half_unit,
    printed_uncertainty,
    read_fraction,
    sentence_around,
    symbol_binds,
    symbol_terms,
    value_in_quote,
    verify_quote,
)
from app.spec.units import unit_conflict, unit_mismatch

_DOWNGRADED: Final = "Downgraded from STATED by code:"
# Wording that offers a value as advice, a range or a search, not as the value a run used.
_ADVISORY: Final = re.compile(
    r"\b(good defaults?|default settings?|recommend\w*|we suggest|grid|(?<!beam )search\w*|tried|"
    r"explored|range|ranging|e\.g\.|typical\w*|common\w*|works? well|in practice|"
    r"values? of|chosen from|tuned)\b|\{"
    # v1.14 F2: "between" only as "between <number> and"; "sweep" not as a count ("10000 sweeps").
    # Review S5: words before the first number and lists ("between 32, 64, 128 and 256") count;
    # the quote is normalised first, so a Unicode minus reads as "-".
    r"|\bbetween\s+(?:[a-z]+\s+){0,2}-?\.?\d[^;]{0,40}?\band\b|(?<!\d)(?<!\d )\bsweep\w*"
)
# DEFAULTED needs a source outside the paper: a framework default, or another cited paper.
_FRAMEWORKS: Final = re.compile(
    r"\b(pytorch|torch|tensorflow|keras|jax|flax|optax|scikit-learn|sklearn|numpy|scipy|"
    r"hugging ?face|transformers|xgboost|lightgbm)\b",
    re.IGNORECASE,
)
_CITATION: Final = re.compile(r"\bet al\.?|\b(19|20)\d{2}\b|\[\d+\]")
_SELF_SOURCE: Final = re.compile(
    r"\b(this|the) (paper|work|study|manuscript)|\b(appendix|algorithm|section|table|figure|"
    r"eq\.?|equation) \w+|\bhere\b|\bpaper'?s\b",
    re.IGNORECASE,
)


def parse_value(text: str) -> ParameterValue:
    """Read a proposed value: "" is absent, then a number or boolean if it is one, else text."""
    cleaned = text.strip()
    if not cleaned:
        return None
    if cleaned.lower() in {"true", "false"}:
        return cleaned.lower() == "true"
    fraction = read_fraction(cleaned)  # "1/4" is the number 0.25, not a word
    if fraction is not None:
        return fraction
    try:
        number = float(cleaned)
    except ValueError:
        return cleaned
    return number if math.isfinite(number) else cleaned


_TARGET_WINDOW: Final = 6
# Words a table row label may carry beyond the target's own terms: units and formats only
# (EVALUATION_PLAN v1.11, science audit). Anything else names a different quantity.
_ROW_UNIT_WORDS: Final = frozenset(
    {"percent", "percentage", "fraction", "proportion", "per", "day", "days", "number",
     "count", "value", "mean", "total"}
)  # fmt: skip
_STD_HEADER: Final = re.compile(r"\b(std|s\.d\.|sd|stdev|standard deviation|se|sem)\b|\u00b1")
_STOPWORDS: Final = frozenset(
    {"the", "of", "a", "an", "and", "on", "in", "with", "for", "at", "to"}
)


def _target_terms(item: ProposedTarget) -> list[str]:
    words = re.findall(r"[a-z]+", f"{item.metric} {item.description}".lower())
    return [word for word in words if word not in _STOPWORDS and len(word) > 2]


def _is_about(value: ParameterValue, quote: str, path: str) -> bool:
    """A number must be the one nearest a word from its parameter's name, or be bound by "=" to
    the symbol its path names (v1.14 F1)."""
    return (
        not isinstance(value, float)
        or symbol_binds(value, quote, symbol_terms(path))
        or initial_binds(value, quote, path)
        or number_is_about(value, quote, name_terms(path))
        or phrase_binds(value, quote, name_terms(path))
    )


def _parse_number(text: str) -> float | None:
    """A target's number in the paper's own unit: "0.95%" is 0.95 (percent)."""
    value = parse_value(text)
    if isinstance(value, str) and value.endswith("%"):
        value = parse_value(value[:-1])
    return value if isinstance(value, float) else None


@dataclass
class _Checker:
    paper_id: UUID
    pages: dict[int, PageIndex]
    evidence: dict[UUID, VerifiedQuote] = field(default_factory=dict)
    tables: dict[int, list[ParsedTable]] = field(default_factory=dict)
    rejected: list[RejectedQuote] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    unit_conflicts: list[str] = field(default_factory=list)

    def verify(self, item: ProposedEvidence, used_by: str) -> VerifiedQuote | None:
        page = self.pages.get(item.page)
        reason = "the cited page does not exist"
        if page is not None:
            match = verify_quote(item.quote, page)
            if match.verified and match.bbox is not None:
                identity = f"{self.paper_id}:{item.page}:{match.text}"
                quote = VerifiedQuote(
                    id=uuid5(NAMESPACE_URL, identity),
                    page=item.page,
                    quote=match.text,  # the page's words, so the model cannot alter the evidence
                    score=match.score,
                    bbox=match.bbox,
                    rects=match.rects,
                )
                self.evidence[quote.id] = quote
                return quote
            reason = match.reason or "not verified"
        self.rejected.append(
            RejectedQuote(page=item.page, quote=item.quote, reason=reason, used_by=used_by)
        )
        return None

    def verify_all(self, items: Sequence[ProposedEvidence], used_by: str) -> list[VerifiedQuote]:
        return [quote for item in items if (quote := self.verify(item, used_by)) is not None]

    def completed(self, quote: VerifiedQuote, used_by: str) -> VerifiedQuote | None:
        """The verified quote extended, by code and from the page only, to its sentence end."""
        page = self.pages[quote.page]
        sentence = complete_sentence(quote.quote, page)
        if sentence is None:
            return None
        extended = self.verify(ProposedEvidence(quote=sentence, page=quote.page), used_by)
        if extended is not None:
            self.warnings.append(
                f"{used_by}: the quote was completed to the end of its sentence by code"
            )
        return extended

    def in_sentence(
        self, quotes: list[VerifiedQuote], value: float, path: str
    ) -> list[VerifiedQuote]:
        """The quotes widened, from the page only, to the sentence they stand in, kept when that
        sentence ties the value to the parameter."""
        found = []
        for quote in quotes:
            sentence = sentence_around(quote.quote, self.pages[quote.page])
            if sentence is None or not _is_about(value, sentence, path):
                continue
            widened = self.verify(ProposedEvidence(quote=sentence, page=quote.page), path)
            if widened is not None and _is_about(value, widened.quote, path):
                self.warnings.append(f"{path}: the quote was widened to its sentence by code")
                found.append(widened)
        return found

    def spec_item(self, item: ProposedSpecItem, used_by: str) -> SpecItem:
        quotes = self.verify_all(item.evidence, used_by)
        return SpecItem(
            text=item.text, evidence_ids=tuple(q.id for q in quotes), verified=bool(quotes)
        )

    def parameter(self, item: ProposedParameter) -> LedgerEntry:
        quotes = self.verify_all(item.evidence, item.path)
        value = parse_value(item.value)
        label = ProvenanceLabel(item.label)
        rationale = item.rationale
        evidence = quotes
        alternatives = tuple(item.alternatives)
        source = item.default_source or None

        def assumed(why: str, *, clear_value: bool = False) -> None:
            nonlocal label, rationale, value, alternatives, evidence
            label = ProvenanceLabel.ASSUMED
            rationale = f"{why} {rationale}"
            if clear_value and value is not None:
                alternatives = (*alternatives, str(value))
                value = None

        if label is ProvenanceLabel.STATED:
            containing = [q for q in quotes if value_in_quote(value, q.quote)]
            if value is not None and not containing:
                # v1.14 F4: a quote that stops before its value ("Results are aver-") is
                # completed from the page only, as targets already are, then checked again.
                # Only a completion that holds the value is verified and recorded (review S3),
                # so nothing else leaves evidence or a "completed by code" warning behind.
                holding = [
                    q
                    for q in quotes
                    if (sentence := complete_sentence(q.quote, self.pages[q.page])) is not None
                    and value_in_quote(value, sentence)
                ]
                completed = (self.completed(q, f"{item.path} (completed by code)") for q in holding)
                containing = [
                    q for q in completed if q is not None and value_in_quote(value, q.quote)
                ]
            supporting = [q for q in containing if _is_about(value, q.quote, item.path)]
            if containing and not supporting and isinstance(value, float):
                # The quote holds the value but not the name. The name may stand earlier in the
                # same sentence ("early stopping with a window size of 10, i.e. we stop ... 10"):
                # the page's whole sentence is checked by the same rule, and becomes the evidence.
                supporting = self.in_sentence(containing, value, item.path)
            firm = [q for q in supporting if not _ADVISORY.search(normalise(q.quote))]
            mismatch = (
                next(
                    (m for q in firm if (m := unit_mismatch(item.path, value, q.quote))),
                    None,
                )
                if isinstance(value, float)
                else None
            )
            conflict = (
                unit_conflict(value, [q.quote for q in firm]) if isinstance(value, float) else None
            )
            if firm and mismatch:
                evidence = firm
                assumed(f"{_DOWNGRADED} {mismatch}.")
            elif firm and conflict:
                evidence = firm
                self.unit_conflicts.append(
                    f"{item.path}: quotes give {value:g} in different units ({', '.join(conflict)})"
                )
                alternatives = (*alternatives, *(f"{value:g} {unit}" for unit in conflict))
                assumed(f"{_DOWNGRADED} its quotes give the value in different units.")
            elif firm:
                evidence = firm
            elif supporting:
                assumed(
                    f"{_DOWNGRADED} the quote is a recommendation or a search range.",
                    clear_value=True,
                )
            elif containing:
                assumed(f"{_DOWNGRADED} the value is not tied to this parameter in its quote.")
            elif quotes:
                assumed(f"{_DOWNGRADED} the value is not in its verified quote.")
            else:
                assumed(f"{_DOWNGRADED} no quote could be verified.")
        elif label is ProvenanceLabel.DEFAULTED:
            if not source:
                assumed("Downgraded from DEFAULTED by code: no source given.")
            elif _SELF_SOURCE.search(source):
                # A value the paper only offers as advice is not the value its runs used.
                assumed(
                    "Downgraded from DEFAULTED by code: its source is the paper itself.",
                    clear_value=True,
                )
            elif not (_FRAMEWORKS.search(source) or _CITATION.search(source)):
                assumed(
                    "Downgraded from DEFAULTED by code: the source is neither a framework "
                    "default nor a cited paper."
                )
        return LedgerEntry(
            path=item.path,
            value=value,
            label=label,
            evidence_ids=tuple(q.id for q in evidence),
            confidence=min(1.0, max(0.0, item.confidence)),
            inferable=item.inferable,
            alternatives=alternatives,
            impact=item.impact,
            rationale=rationale,
            default_source=source if label is ProvenanceLabel.DEFAULTED else None,
        )

    def table_row(
        self, item: ProposedTarget, reported: float | None, pages: set[int]
    ) -> VerifiedQuote | None:
        """A table value read from its own row (EVALUATION_PLAN v1.11).

        In a table printed as label lines each followed by its value, a model often quotes the
        caption or the label alone. Code then looks, on the cited pages only, for a line that
        names the target (at least two of its terms, or its only one) directly followed by a line
        that is exactly the reported number, and verifies those two lines as the evidence.
        """
        if reported is None:
            return None
        terms = set(_target_terms(item))
        if not terms:
            return None
        needed = min(2, len(terms))

        def named(word: str) -> bool:
            return any(
                word == t
                or (min(len(word), len(t)) >= 4 and (word.startswith(t) or t.startswith(word)))
                for t in terms
            )

        rows: list[tuple[int, str, str]] = []
        for number in sorted(pages):
            page = self.pages.get(number)
            if page is None:
                continue
            for label, cell in zip(page.spans, page.spans[1:], strict=False):
                words = {
                    w
                    for w in re.findall(r"[a-z]+", label.text.lower())
                    if len(w) > 2 and w not in _STOPWORDS
                }
                if sum(named(w) for w in words) < needed:
                    continue
                # Science audit (Stage 7): a label naming something the target does not (an
                # "SIR model" row for an SEIR target) is another quantity; only unit words pass.
                if any(not named(w) and w not in _ROW_UNIT_WORDS for w in words):
                    continue
                rows.append((number, label.text, cell.text))
        # Two rows that both name the target: code cannot tell which, so it takes neither.
        if len(rows) != 1:
            return None
        number, label_text, cell_text = rows[0]
        if _parse_number(cell_text.strip()) != reported:
            return None
        row = self.verify(
            ProposedEvidence(quote=f"{label_text} {cell_text}", page=number),
            f"target: {item.description}",
        )
        if row is None or not value_in_quote(reported, row.quote):
            return None
        self.warnings.append(f"{item.description}: the value was read from its table row by code")
        return row

    def target(self, item: ProposedTarget) -> ExtractedTarget | str:
        """The checked target, or a sentence saying why it was dropped."""
        quotes = self.verify_all(item.evidence, f"target: {item.description}")
        reported = _parse_number(item.value)
        if not quotes:
            # The model may glue table lines together (EVALUATION_PLAN v1.11, s7_sir_02); the
            # value's own row on a cited page is still checked, by code and from the page only.
            row = self.table_row(item, reported, {e.page for e in item.evidence})
            if row is None:
                return f"{item.description}: no quote could be verified"
            quotes = [row]
        kind = item.kind
        if kind is TargetKind.QUALITATIVE and reported is not None:
            self.warnings.append(
                f"{item.description}: proposed as qualitative but has a value; treated as scalar"
            )
            kind = TargetKind.SCALAR
        # Code decides this (blueprint 4.4): a model's doubt must not remove a claim from testing.
        testable = kind is not TargetKind.QUALITATIVE
        if testable and not item.testable:
            self.warnings.append(f"{item.description}: the model doubted this target is testable")
        observed: dict[str, object] = {}
        sigma: dict[str, object] | None = None
        evidence = quotes[0]
        if kind is TargetKind.SCALAR:
            supporting = [q for q in quotes if value_in_quote(reported, q.quote)]
            if reported is not None and not supporting:
                completed = (self.completed(q, f"target: {item.description}") for q in quotes)
                supporting = [
                    q for q in completed if q is not None and value_in_quote(reported, q.quote)
                ]
            if reported is not None and not supporting:
                row = self.table_row(item, reported, {q.page for q in quotes})
                supporting = [row] if row is not None else []
            if reported is None or not supporting:
                return f"{item.description}: the reported value is not in its verified quote"
            evidence = supporting[0]
            terms = _target_terms(item)
            tied = any(
                number_is_about(reported, q.quote, terms, window=_TARGET_WINDOW) for q in supporting
            )
            if not tied:
                self.warnings.append(
                    f"{item.description}: nothing in the quote ties {item.value} to this result"
                )
            observed = {"value": reported}
            sigma = self._uncertainty(item, reported, supporting, evidence)
        elif kind is TargetKind.CURVE:
            observed = {"figure_ref": item.figure_ref or None}
        return ExtractedTarget(
            kind=kind,
            description=item.description,
            metric=item.metric or None,
            split=item.split or None,
            observed=observed,  # type: ignore[arg-type]
            sigma=sigma,  # type: ignore[arg-type]
            # Kept even when not testable, so classification can report it as "Not testable".
            primary=item.primary,
            testable=testable,
            evidence_id=evidence.id,
        )

    def _uncertainty(
        self,
        item: ProposedTarget,
        value: float,
        quotes: list[VerifiedQuote],
        evidence: VerifiedQuote,
    ) -> dict[str, object] | None:
        """A +/- or std printed next to the value, else the std column of the value's table
        row, else half the last printed digit. Another number in the quote never counts."""
        for quote in quotes:
            spread = printed_uncertainty(value, quote.quote)
            if spread is not None:
                return {"kind": "reported", "value": spread}
        spread = self._table_std(value)
        if spread is not None:
            return {"kind": "reported", "value": spread, "source": "table"}
        if _parse_number(item.uncertainty) is not None:
            self.warnings.append(
                f"{item.description}: the reported uncertainty is not printed next to the value"
            )
        match = find_number(value, evidence.quote)
        return None if match is None else {"kind": "rounding", "value": printed_half_unit(match)}

    def _table_std(self, value: float) -> float | None:
        """The std column of the one table row that prints this value."""
        found = []
        for tables in self.tables.values():
            for table in tables:
                if len(table.rows) < 2:
                    continue
                header = [normalise(cell or "") for cell in table.rows[0]]
                spread_columns = [i for i, name in enumerate(header) if _STD_HEADER.search(name)]
                for row in table.rows[1:]:
                    cells = [cell or "" for cell in row]
                    if not any(find_number(value, cell) for cell in cells):
                        continue
                    for column in spread_columns:
                        number = _parse_number(cells[column]) if column < len(cells) else None
                        if number is not None:
                            found.append(abs(number))
        return found[0] if len(found) == 1 else None


def _deduplicated(
    entries: list[LedgerEntry],
) -> tuple[list[LedgerEntry], list[str]]:
    """One entry per path. Disagreeing entries are flagged and can no longer count as STATED."""
    by_path: dict[str, LedgerEntry] = {}
    conflicts = []
    for entry in entries:
        kept = by_path.get(entry.path)
        if kept is None or kept.value is None:
            by_path[entry.path] = entry
        elif entry.value is not None and kept.value != entry.value:
            conflicts.append(f"{entry.path}: {kept.value!r} and {entry.value!r} both proposed")
            by_path[entry.path] = kept.model_copy(
                update={
                    "label": ProvenanceLabel.ASSUMED,
                    "alternatives": (*kept.alternatives, str(entry.value)),
                    "rationale": f"Quotes conflict, so code cannot treat it as stated. "
                    f"{kept.rationale or ''}".strip(),
                }
            )
    return list(by_path.values()), conflicts


def _stated_number(entries: list[LedgerEntry], *suffixes: str) -> LedgerEntry | None:
    """The one STATED number with this name. Two would mean two experiments: use neither."""
    found = [
        entry
        for entry in entries
        if entry.label is ProvenanceLabel.STATED
        and entry.path.rsplit(".", 1)[-1] in suffixes
        and isinstance(entry.value, int | float)
    ]
    return found[0] if len(found) == 1 else None


def _as_number(value: ParameterValue) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError("expected a number")
    return float(value)


def _derive_total_steps(entries: list[LedgerEntry], conflicts: list[str]) -> list[LedgerEntry]:
    """steps = epochs x ceil(N / batch), only from values that are themselves STATED."""
    epochs = _stated_number(entries, "epochs", "num_epochs")
    batch = _stated_number(entries, "batch_size")
    train = _stated_number(entries, "train_size", "num_train", "training_samples")
    if epochs is None or batch is None or train is None or _as_number(batch.value) <= 0:
        return entries
    steps = _as_number(epochs.value) * math.ceil(_as_number(train.value) / _as_number(batch.value))
    derived = LedgerEntry(
        path="optimization.total_steps",
        value=steps,
        label=ProvenanceLabel.DERIVED,
        evidence_ids=(*epochs.evidence_ids, *batch.evidence_ids, *train.evidence_ids),
        confidence=None,
        inferable=False,
        alternatives=(),
        impact=None,
        rationale="Computed by code: epochs x ceil(train_size / batch_size).",
    )
    for index, entry in enumerate(entries):
        if entry.path == derived.path and entry.label is ProvenanceLabel.STATED:
            if entry.value != steps:
                conflicts.append(f"{entry.path}: stated {entry.value!r}, computed {steps!r}")
                entries[index] = entry.model_copy(
                    update={
                        "label": ProvenanceLabel.ASSUMED,
                        "evidence_ids": entry.evidence_ids,
                        "alternatives": (*entry.alternatives, str(steps)),
                        "rationale": "Stated and computed totals disagree, so code cannot treat "
                        f"it as stated. {entry.rationale or ''}".strip(),
                    }
                )
            return entries
    return [entry for entry in entries if entry.path != derived.path] + [derived]


def _dataset_text(spec: MethodSpec) -> str:
    return " ; ".join(item.text.lower() for item in spec.datasets)


def _dataset_is_known(spec: MethodSpec) -> bool:
    """The registry of prepared datasets decides, by any name it goes by."""
    text = _dataset_text(spec)
    return bool(prepared_in(text)) or "digits" in text


def check_proposal(
    proposal: ExtractionProposal,
    pages: dict[int, PageIndex],
    *,
    paper_id: UUID,
    tables: dict[int, list[ParsedTable]] | None = None,
) -> CheckedExtraction:
    checker = _Checker(paper_id, pages, tables=tables or {})
    proposed = proposal.method_spec
    spec = MethodSpec(
        objective=checker.spec_item(proposed.objective, "spec.objective"),
        datasets=tuple(checker.spec_item(item, "spec.datasets") for item in proposed.datasets),
        model=checker.spec_item(proposed.model, "spec.model"),
        objective_fn=checker.spec_item(proposed.objective_fn, "spec.objective_fn"),
        optimization=checker.spec_item(proposed.optimization, "spec.optimization"),
        initialization=(
            checker.spec_item(proposed.initialization, "spec.initialization")
            if proposed.initialization.text
            else None
        ),
        evaluation=checker.spec_item(proposed.evaluation, "spec.evaluation"),
        experiments=tuple(
            checker.spec_item(item, "spec.experiments") for item in proposed.experiments
        ),
        environment=(
            checker.spec_item(proposed.environment, "spec.environment")
            if proposed.environment.text
            else None
        ),
    )

    warnings = []
    data_availability = proposal.profile.data_availability
    if data_availability is DataAvailability.PUBLIC_AUTO and not _dataset_is_known(spec):
        data_availability = DataAvailability.PUBLIC_MANUAL
        warnings.append("no dataset in the registry: data_availability set to public_manual")
    profile_quotes = checker.verify_all(proposal.profile.evidence, "profile")
    profile = ReproducibilityProfile(
        paper_class=proposal.profile.paper_class,
        compute_class=proposal.profile.compute_class,
        data_availability=data_availability,
        code_availability=proposal.profile.code_availability or None,
        framework=proposal.profile.framework,
        evidence_ids=tuple(q.id for q in profile_quotes),
        prepared_datasets=prepared_in(_dataset_text(spec)),
    )

    entries, conflicts = _deduplicated([checker.parameter(p) for p in proposal.parameters])
    conflicts = [*checker.unit_conflicts, *conflicts]
    entries = _derive_total_steps(entries, conflicts)

    targets: list[ExtractedTarget] = []
    dropped: list[str] = []
    for item in proposal.targets:
        checked = checker.target(item)
        if isinstance(checked, str):
            dropped.append(checked)
        else:
            targets.append(checked)

    return CheckedExtraction(
        profile=profile,
        method_spec=spec,
        ledger=tuple(entries),
        targets=tuple(targets),
        evidence=tuple(checker.evidence.values()),
        rejected_quotes=tuple(checker.rejected),
        dropped_targets=tuple(dropped),
        conflicts=tuple(conflicts),
        warnings=(*warnings, *checker.warnings),
    )


def check_user_target(
    item: ProposedTarget,
    pages: dict[int, PageIndex],
    *,
    paper_id: UUID,
    tables: dict[int, list[ParsedTable]] | None = None,
) -> tuple[ExtractedTarget, list[VerifiedQuote], list[str]] | str:
    """A target the owner adds from the paper (Stage 6), checked by exactly the code that checks
    the Extractor's targets: its quote verified on its page, its value inside that quote, its
    uncertainty read the same way, its warnings kept (a table row such as "ResNet 20 0.27M 8.75"
    cannot tie its number to a word, as for the Extractor). Returns the reason when refused."""
    checker = _Checker(paper_id, pages, tables=tables or {})
    result = checker.target(item)
    if isinstance(result, str):
        reasons = [r.reason for r in checker.rejected]
        return result + (f" ({'; '.join(reasons)})" if reasons else "")
    return result, list(checker.evidence.values()), list(checker.warnings)


OWNER_ADDED: Final = "Added by the owner from the paper; the quote and value were verified by code."
# Stage 7 (U-S6-5 decision): an agent operating the owner's account is never the owner.
OPERATOR_ADDED: Final = (
    "Added by the operator {actor} (an agent on the owner's account, not a person) from the "
    "paper; the quote and value were verified by code."
)


def check_user_parameter(
    path: str,
    value: str,
    quote: ProposedEvidence,
    pages: dict[int, PageIndex],
    *,
    paper_id: UUID,
    operator: str | None = None,
) -> tuple[LedgerEntry, list[VerifiedQuote]] | str:
    """A ledger value the owner adds from the paper (Stage 6), checked by the Extractor's own
    parameter checks. Only a value that stays STATED (quote on its page, value in the quote,
    about the parameter, no unit conflict) is accepted; anything else is refused with why."""
    checker = _Checker(paper_id, pages)
    entry = checker.parameter(
        ProposedParameter(
            path=path,
            value=value,
            label="STATED",
            evidence=[quote],
            default_source="",
            confidence=1.0,
            inferable=False,
            alternatives=[],
            impact="medium",
            rationale=OPERATOR_ADDED.format(actor=operator) if operator else OWNER_ADDED,
        )
    )
    if entry.label is not ProvenanceLabel.STATED:
        reasons = [r.reason for r in checker.rejected]
        why = entry.rationale or ""
        return f"{path} = {value!r} is not supported by the quote: {why} {'; '.join(reasons)}"
    used = set(entry.evidence_ids)
    return entry, [q for q in checker.evidence.values() if q.id in used]


def verify_evidence(
    item: ProposedEvidence, pages: dict[int, PageIndex], *, paper_id: UUID
) -> VerifiedQuote | None:
    """One quote through the same verifier the Method Spec uses (UI overhaul: the paper overview
    and answers to questions). The id is the paper's stable evidence id for that page and text."""
    return _Checker(paper_id, pages).verify(item, "overview")


def numbers_supported(text: str, quote: str) -> bool:
    """Every number written in a model's sentence appears in its verified quote, so a summary
    cannot state a figure its evidence does not hold."""
    return all(value_in_quote(n.value, quote) for n in numbers_in(normalise(text)))
