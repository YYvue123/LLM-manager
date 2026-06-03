---
name: playwright-test-workflows
description: Run imported Cursor Playwright commands in Codex. Use when the user says pw-plan, pw-generate, pw-heal, pw-coverage, Cursor commands, Playwright planner-generator-healer workflow, or end-to-end test coverage workflow.
---

# playwright-test-workflows

Use this skill when the user mentions Cursor command names `pw-plan`, `pw-generate`, `pw-heal`, `pw-coverage`, or asks to run the imported Cursor Playwright testing commands in Codex.

## Imported Cursor Commands

### pw-plan

Use `playwright-test-planner` for the requested feature.

- Feature under test: user's arguments.
- Seed file: `frontend/e2e/seed.spec.ts`.
- Save the plan under `frontend/specs/` with a filename like `<feature>.plan.md`.
- Before starting, ensure frontend `http://127.0.0.1:5173` and backend `http://127.0.0.1:8000` are running.

### pw-generate

Use `playwright-test-generator` to generate executable Playwright tests from the requested plan.

- Plan file: user's arguments, for example `frontend/specs/datasets.plan.md`, optionally with a section such as `1.1`.
- Seed file: `frontend/e2e/seed.spec.ts`.
- Write generated `.spec.ts` files under `frontend/e2e/`.
- Execute scenarios one by one and verify selectors/assertions in the live browser.

### pw-heal

Use `playwright-test-healer` to run and fix tests under `frontend/e2e/`.

- Fix selector drift, assertions, and timing issues with robust maintainable code.
- If a correct test cannot be made to pass because the application behavior is wrong, mark it with `test.fixme()` and add a short comment explaining the mismatch.
- Ensure frontend and backend services are running before healing.

### pw-coverage

Run the imported workflow serially, never in parallel:

1. Use `playwright-test-planner` to explore the feature and write `frontend/specs/<feature>.plan.md`.
2. For each scenario in the plan, use `playwright-test-generator` to create a corresponding `.spec.ts` under `frontend/e2e/`.
3. Use `playwright-test-healer` to run all tests and fix failures until they pass or are reasonably marked `test.fixme()`.

