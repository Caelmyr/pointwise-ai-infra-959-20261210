# Operator interface

A review window takes `name`, `horizon`, `threshold` as an exact string, and `minimum` observations. Upload a JSON list of observation rows to `record WINDOW FILE`. Observations contain `id`, `start`, `end`, and `outcome`, which can be `ready`, `revoked`, or `watch-stop`. Start and end are on the same attempt clock, and the end must be later than the start. A window-specific observation ID permits identical retransmission and rejects contradictory content. A sealed window retains an immutable fingerprint of its settings and observations.

`report` returns completed ages, completed-latency percentiles, the historical dashboard curve and the configured horizon verdict. A missing age supported by the observed interval yields a null estimate. `inventory` lists terminal outcomes. `observations`, `export-observations`, and `span-report` provide selected evidence without editing the window. `compare` lists the dashboard fields that match across two windows.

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
| `/handback` | POST | the handback document |
| `/ready` | POST | the completed report |
| `/mount` | POST | `name` identifying the report |
| `/invoke` | POST | `job` and `values` containing a vector |

Send JSON with the matching Content-Type. Replies use 200 for accepted operations, 400 for an invalid request, 404 for a missing resource, and 409 for incompatible stored state.
