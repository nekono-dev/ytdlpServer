# Development workflow: OpenSpec

This repository uses OpenSpec (spec-driven development).
Current specs live in `openspec/specs/`; proposed changes live in `openspec/changes/<change-id>/`.

## First decide: does the request touch the spec?

Before editing anything, decide whether the request changes what the system is specified to do:
observable behavior, commands or APIs, data formats, or requirements.

- **Yes**: use OpenSpec. Start with the `openspec-propose` skill (use `openspec-explore` first if the request is unclear).
  Do not edit application code for it before a proposal exists. Check `openspec/specs/` for related requirements.
- **No**: make the change directly, without OpenSpec. Examples: typos, comments, formatting, documentation wording,
  refactoring with no behavior change, a fix that restores behavior the specs already describe.

If it is unclear, say which way you chose and why.

## Follow the OpenSpec skills as written

The skills decide when to stop and wait for the user. Follow them; do not skip their steps or their stops.
The usual flow is `openspec-propose` → (user reviews the proposal and asks to apply) → `openspec-apply-change` →
`openspec-verify-change` → `openspec-archive-change`.

Run OpenSpec commands as `node .openspec-bootstrap/openspec.mjs <command>` (the skills already do this).

## Project notes

<!-- Add project-specific instructions below (build, test, conventions). -->

- Durable documentation lives in `docs/` (`docs/architecture.md`, `docs/development.md`, `docs/manual/`), not in `openspec/specs/`.
  When a change alters behavior, configuration or structure, update the matching document in the same change.
- OpenSpec artifacts are disposable here: use a change to plan and review work, and do not treat an empty
  `openspec/specs/` as missing work.
