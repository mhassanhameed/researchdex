## What and why

<!-- One or two sentences: what this PR does and why. Link the issue, ADR or plan item. -->

## How it was verified

<!-- Commands you ran and what you saw. Screenshots for UI changes. -->
- [ ] `make check` passes locally
- [ ] `make web-check` passes locally (frontend changes)
- [ ] New behaviour has a known-answer test

## Contracts and API

- [ ] No contract, event type or API route changed
- [ ] OR: changed, `make contracts` run, `contracts/CHANGELOG.md` updated, `SCHEMA_VERSION` bumped

## Safety

- [ ] No secrets, keys or real credentials added
- [ ] Generated code (if any) runs only through the sandbox
- [ ] Paper text (if any) is passed to models as delimited data, not instructions

## Database

- [ ] No model change
- [ ] OR: migration generated with `make migration`, read, and committed with the model change

## Honesty

- [ ] Nothing is called "reproduced" unless the verdict rules produced it
- [ ] No provenance label is upgraded without evidence
