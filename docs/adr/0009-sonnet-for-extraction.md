# ADR 0009: Sonnet for extraction during Stage 2

- **Status:** accepted
- **Date:** 2026-11-09
- **Deciders:** Hassan

## Context

Blueprint §8 routes extraction to Opus. The project's Anthropic credit is $5, and Stage 2 has a
$2.00 cap on real API calls for creating recordings.

## Decisions

1. Every API call in Stage 2 uses `claude-sonnet-5-5`. The gateway's router enforces it.
2. The `fallbacks` request parameter is not sent, because it could route a refused request to
   another model. A refusal is a typed failure.
3. Real calls happen only in `make llm-record`. `LLM_MODE=replay` is the default, and a miss fails
   visibly.
4. A pre-flight check refuses any call when cumulative spend plus the call's worst case would pass
   $2.00. Cumulative spend is kept in a committed append-only file as well as `model_calls`.
5. If the CC1 recording costs more than 2× its ~$0.12 estimate, recording stops for a decision.

## Consequences

This departs from blueprint §8. Extraction quality on Sonnet is what Stage 2's results measure, and
they say nothing about Opus. Revisit routing when the budget allows.
