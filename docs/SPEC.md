# Operator interface

A review window takes `name`, `horizon`, `threshold` as an exact string, and `minimum` observations. Upload a JSON list of observation rows to `record WINDOW FILE`. Observations contain `id`, `start`, `end`, and `outcome`, which can be `ready`, `revoked`, or `watch-stop`. Start and end are on the same attempt clock, and the end must be later than the start. A window-specific observation ID permits identical retransmission and rejects contradictory content. A sealed window retains an immutable fingerprint of its settings and observations.

`report` returns completed ages, completed-latency percentiles, the historical dashboard curve and the configured horizon verdict. A missing age supported by the observed interval yields a null estimate. `inventory` lists terminal outcomes. `observations`, `export-observations`, and `span-report` provide selected evidence without editing the window. `compare` lists the dashboard fields that match across two windows.

## Evidence diagnosis and disposition chain

`diagnose WINDOW [--age N]` renders the duty verdict at the window's `horizon` (or an explicit checkpoint age). Each record is one independent attempt timed on its own monotonic clock (`age = end - start`). The three outcomes have different evidence meaning: `ready` at or before the checkpoint is a confirmed ready-pool success; `revoked` ends the attempt definitively (the device is withdrawn and it can never become ready) and remains a non-ready count at any age; `watch-stop` only exhausts the pre-allocated observation budget, so a stop at or before the checkpoint is censored and removed from the resolved denominator, while a stop after the checkpoint proves the attempt was observed through the checkpoint.

The estimate is `confirmed_ready / resolved_at_checkpoint`, returned as an exact fraction together with `bounds` (conservative lower, complete-case point, optimistic upper), the configured `threshold`, signed `margin`, `status` (`supported` or `pending-proof`), `pending_reasons`, the adopted `observation_window` (age, rule, age span, distinct ages, clock origins), `evidence_classes`, the sealed evidence `digest`/`pinned` flag, the legacy dashboard estimate for side-by-side comparison, `disposition` (`keep-cold-start`, `hand-back-slot` or `await-evidence`) and a readable `basis`. The result is invariant to clock-origin moves, delivery splits, reordering and identical re-delivery because it is a pure function of the normalized records; conflicting IDs are rejected at intake. If the sample is below `minimum`, no record reaches the checkpoint age, or no evidence resolves at the checkpoint, the verdict is `pending-proof` with null estimate and threshold result; no slot is moved and history is preserved. `compare-diagnosis LEFT RIGHT` returns both verdicts and a contrast block. The same read verdict is also available as the `diagnosis` CLI command and `/diagnosis` route; the chain is also reachable as `resolve`, and the ledger as `receipt-disposition` / `receipt-dispositions` with the matching `/receipt-disposition(s)` routes.

`triage FILE` takes the same document as `handback` (`id`, `job`, `window`, `mode`, optional transfer `next_attempt`/`destination`, and optional integer `age`). In one transaction it diagnoses the window and then: pending → `action: "pending-proof"` with no lease change; threshold met → `action: "keep-cold-start"` with a durable `triage-decision` audit row and the existing `receive-ready`/`mount`/`invoke` path left to the operator; below threshold → the existing `handback` operation runs (release plus transfer snapshot resume or defer queue row) and its result is returned under `handback`.

## Stale receipt boundary

A completed report for an attempt that has left the service path (the job's active attempt moved by a handback, or the attempt is `retired`) is still validated for build digest, registered slot/epoch and completed pages. If it is valid but out of path, `receive-ready` stores it in the durable `receipt_dispositions` ledger and replies `phase: "quarantined"`, `disposition: "quarantined-stale"`, `publishable: false` with the `stale-attempt-out-of-service` reason; it is never inserted into `reports` and cannot be mounted, so the old attempt cannot be published or restore the prediction route. `disposition REPORT` and `dispositions [--attempt ATTEMPT]` read the ledger after restart. Identical replay is idempotent; a conflicting re-delivery of the same report id is rejected without overwriting the retained disposition.

## Slot and execution operations

A slot has a unique name, integer memory capacity and a pool chosen from `surge`, `standby` or `regular`. Each occupation advances its epoch. Register a model with its weights, intercept, memory requirement and cache page count. A launch selects a build, slot, job and globally unique attempt. `progress` records the new total prepared pages for an active attempt.

The transfer request takes `id`, `job`, `window`, `mode=transfer`, `next_attempt` and `destination`. The source lease is released and the standby slot begins warming under a different attempt. A defer request supplies `mode=defer` and leaves placement fields absent. `dispatch` accepts an `attempt` and `slot` and starts the first deferred job from an empty cache. `queue --all` also displays consumed queue entries.

A completed report has `id`, `attempt`, `slot`, `epoch`, `build`, `digest`, and `pages`. The report's artifact digest, recorded execution address and completed cache size are validated. `mount REPORT` chooses the report to publish. `invoke JOB VECTOR` takes comma-separated exact inputs, such as `2,4`.

## HTTP request fields

| Route | Method | Input |
| --- | --- | --- |
| `/report` | GET | `name` query |
| `/fleet` | GET | optional `pool` query |
| `/observations` | POST | `name` and `body` containing a list |
| `/seal` | POST | `name` |
| `/diagnose` | GET | `name` and optional `age` query |
| `/compare-diagnosis` | GET | `left` and `right` query |
| `/triage` | POST | the handback document (optional `age`) |
| `/disposition` | GET | `name` of a retained stale receipt |
| `/dispositions` | GET | optional `attempt` query |
| `/handback` | POST | the handback document |
| `/ready` | POST | the completed report |
| `/mount` | POST | `name` identifying the report |
| `/invoke` | POST | `job` and `values` containing a vector |

Send JSON with the matching Content-Type. Replies use 200 for accepted operations (including a quarantined stale receipt, whose body carries `disposition: "quarantined-stale"`), 400 for an invalid request, 404 for a missing resource, and 409 for incompatible stored state.
