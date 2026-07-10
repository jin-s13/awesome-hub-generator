# Survey Synthesis Reliability Design

## Problem statement

The downstream `awesome-world-model-hub` daily update failed on two consecutive scheduled runs in `Run daily update`:

- 2026-07-09 completed five of six survey topics and left `system` unresolved.
- 2026-07-10 completed five of six survey topics and left `theory` unresolved.

The changing failed topic rules out a deterministic topic-specific failure. Checkout, dependency installation, metadata enrichment, interpretation refresh, taxonomy generation, and five sibling survey calls all completed. The direct failure is therefore one survey synthesis result that did not satisfy the required contract.

`_llm_topic_synthesis` currently collapses several distinct conditions into `None`: empty model text, malformed JSON, missing outline arrays, insufficient outline items, and invalid required prefixes. `process_survey_jobs` records only `LLM topic synthesis returned empty result for <topic>` in the temporary job file and does not print it. The workflow then fails strict completeness validation before its commit step, so the detailed temporary job state is lost.

Transport-level exceptions are already retried inside `_llm_call_once`, but a successful HTTP response with an invalid synthesis payload is not retried. This explains why a different one of six concurrent calls can fail on different days while the overall pipeline consistently ends at five of six.

## Goals

- Preserve strict survey completeness: never publish fallback or incomplete synthesis as success.
- Retry transient model-output contract failures at the individual topic level.
- Report the topic, attempt, failure category, and actionable reason in Actions logs.
- Preserve the final reason in `survey_jobs.yaml` and in the raised daily-update error.
- Cover retry success and terminal failure with regression tests.

## Non-goals

- Do not loosen JSON or outline validation.
- Do not silently accept fallback survey text.
- Do not retry unrelated pipeline stages.
- Do not change workflow concurrency or model selection.

## Design

Introduce a typed survey-synthesis failure that carries a stable category and message. Split response validation from the model call so validation can report one of these categories:

- `empty_response`
- `invalid_json`
- `invalid_outline`
- `invalid_outline_zh`

Run each topic synthesis through a bounded attempt loop. Use three total attempts, matching the existing transport retry policy. A valid synthesis returns immediately. A model-output contract failure logs a warning containing topic ID, current attempt, maximum attempts, category, and reason. After the final attempt, raise a terminal error containing the same information.

Transport failures remain handled by the existing LLM client. If that client exhausts its retries and returns empty text, the topic-level layer classifies the result as `empty_response` and retries the complete topic request. This intentionally covers the current abstraction, where `_llm_chat` converts exhausted request errors to an empty string.

When `process_survey_jobs` catches a terminal topic failure, it must print a failure line before checkpointing the failed job. The daily-update completeness check must include each unresolved topic's stored error, rather than only listing topic IDs.

## Data flow

1. Build the bounded topic evidence packet and prompt.
2. Call the configured smart model.
3. Validate the response into a synthesis object or a categorized failure.
4. Retry only the failed topic until success or three total attempts.
5. On success, checkpoint the LLM synthesis and mark the job `done`.
6. On terminal failure, log and checkpoint the exact reason, mark the job `failed`, and make the daily update fail with that reason.

## Testing

- A validation test proves malformed JSON reports `invalid_json` rather than returning an unexplained `None`.
- A retry test returns malformed JSON once and valid JSON next, proving two calls occur and the topic succeeds.
- A terminal test returns malformed JSON on all attempts, proving three calls occur and the final error includes topic, category, and attempt count.
- A worker test proves terminal job failures are printed and persisted.
- An update-step test proves the top-level error includes the stored per-topic reason.
- Run the focused literature-survey and update test modules, then the full test suite.

## Success criteria

- A transient invalid response no longer fails the daily update when a later attempt is valid.
- Persistent invalid responses still fail loudly after exactly three attempts.
- GitHub Actions logs identify the failed topic and whether the response was empty, malformed JSON, or structurally invalid.
- Existing successful survey generation behavior remains unchanged.
