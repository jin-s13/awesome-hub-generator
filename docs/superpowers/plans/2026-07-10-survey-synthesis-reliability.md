# Survey Synthesis Reliability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make downstream daily updates recover from transient invalid survey LLM responses while preserving strict, actionable failure after three unsuccessful attempts.

**Architecture:** `scripts/literature_survey.py` will validate model text through a categorized exception and retry each topic synthesis at the result-contract boundary. Worker and update orchestration will surface the persisted category and reason instead of reducing failures to an unresolved topic ID.

**Tech Stack:** Python 3.11, pytest, PyYAML, existing concurrent survey worker and LLM client.

## Global Constraints

- Never accept fallback or incomplete survey synthesis as success.
- Use exactly three total result-level attempts per topic.
- Preserve existing transport retry behavior and workflow concurrency.
- Do not modify the user's existing `.gitignore` change.

---

### Task 1: Categorized validation and bounded topic retry

**Files:**
- Modify: `scripts/literature_survey.py:933-1003`
- Test: `tests/test_literature_survey.py`

**Interfaces:**
- Produces: `SurveySynthesisError(category: str, message: str)` with stable `category` and readable string form.
- Produces: `_validate_topic_synthesis_response(raw: str) -> Dict[str, Any]`.
- Changes: `_llm_topic_synthesis(..., max_attempts: int = 3) -> Dict[str, Any]` returns a valid synthesis or raises `SurveySynthesisError` after the final attempt.

- [ ] **Step 1: Write failing validation tests**

Add tests importing `SurveySynthesisError` and `_validate_topic_synthesis_response`. Assert empty text raises category `empty_response`, malformed JSON raises `invalid_json`, and a valid JSON object with a bad English outline raises `invalid_outline`.

- [ ] **Step 2: Run validation tests and verify RED**

Run: `pytest -q tests/test_literature_survey.py -k 'validate_topic_synthesis_response'`

Expected: collection fails because the new exception and validator do not exist.

- [ ] **Step 3: Implement categorized validation**

Add `SurveySynthesisError`, replace the `None` validation branches with explicit categories, and keep the existing strict outline prefixes and optional literature-review fields unchanged.

- [ ] **Step 4: Run validation tests and verify GREEN**

Run: `pytest -q tests/test_literature_survey.py -k 'validate_topic_synthesis_response'`

Expected: all selected tests pass.

- [ ] **Step 5: Write failing retry tests**

Patch `_llm_chat` through the imported `scripts.generate_interpretations` module. Test malformed JSON followed by valid JSON returns successfully after two calls. Test three malformed responses raise `SurveySynthesisError` containing `topic=method`, `attempts=3/3`, and `category=invalid_json` after exactly three calls.

- [ ] **Step 6: Run retry tests and verify RED**

Run: `pytest -q tests/test_literature_survey.py -k 'topic_synthesis_retries'`

Expected: tests fail because `_llm_topic_synthesis` performs one call and returns `None`.

- [ ] **Step 7: Implement bounded retry**

Wrap the model call and validator in `for attempt in range(1, max_attempts + 1)`. Print a structured warning for each contract failure. Return immediately on valid synthesis and raise a terminal `SurveySynthesisError` after attempt three.

- [ ] **Step 8: Run retry and validation tests**

Run: `pytest -q tests/test_literature_survey.py -k 'validate_topic_synthesis_response or topic_synthesis_retries'`

Expected: all selected tests pass.

### Task 2: Persist and surface terminal failure details

**Files:**
- Modify: `scripts/literature_survey.py:1567-1631`
- Modify: `scripts/update.py:513-520`
- Test: `tests/test_literature_survey.py`
- Test: `tests/test_update.py`

**Interfaces:**
- Consumes: terminal `SurveySynthesisError` string from Task 1.
- Produces: worker output `[survey-worker] failed: <topic>: <reason>` and persisted `job.error`.
- Produces: top-level `RuntimeError` whose unresolved entries use `<topic>: <job.error>`.

- [ ] **Step 1: Write a failing worker diagnostics test**

Create one queued topic, patch `_llm_topic_synthesis` to raise `SurveySynthesisError`, run `process_survey_jobs(workers=1)`, and assert captured stdout includes the topic and category while `survey_jobs.yaml` contains `status: failed` and the same error.

- [ ] **Step 2: Run the worker test and verify RED**

Run: `pytest -q tests/test_literature_survey.py -k 'process_survey_jobs_logs_and_persists_failure'`

Expected: persisted state passes but stdout assertion fails because failures are not printed.

- [ ] **Step 3: Print failures at the checkpoint boundary**

After `apply_completed` records a failure, print one structured line for both sequential and concurrent execution paths. Keep checkpoint writes before printing so the log never claims persistence that did not happen.

- [ ] **Step 4: Run the worker test and verify GREEN**

Run: `pytest -q tests/test_literature_survey.py -k 'process_survey_jobs_logs_and_persists_failure'`

Expected: selected test passes.

- [ ] **Step 5: Write a failing top-level error test**

Extend `TestLiteratureSurveysStep` with a fake processor that writes one failed job containing `error: topic=theory attempts=3/3 category=invalid_json`. Assert `literature_surveys_step` raises a message containing both `theory` and `category=invalid_json`.

- [ ] **Step 6: Run the update test and verify RED**

Run: `pytest -q tests/test_update.py -k 'includes_survey_job_error'`

Expected: assertion fails because the current message only lists the topic ID.

- [ ] **Step 7: Include stored job errors in the daily-update exception**

Format unresolved jobs as the topic ID followed by their non-empty `error`. Do not invent a fallback message for an empty error; emit an explicit `missing job error` diagnostic so malformed state remains visible.

- [ ] **Step 8: Run focused modules**

Run: `pytest -q tests/test_literature_survey.py tests/test_update.py`

Expected: both modules pass with zero failures.

- [ ] **Step 9: Run the full suite and static diff checks**

Run: `pytest -q`

Expected: full suite passes with zero failures.

Run: `git diff --check`

Expected: exit code 0 with no output.

- [ ] **Step 10: Review the final diff**

Run: `git diff -- scripts/literature_survey.py scripts/update.py tests/test_literature_survey.py tests/test_update.py`

Expected: only the designed retry, diagnostics, and regression-test changes are present.
