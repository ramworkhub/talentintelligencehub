# Orchestration Engine — Contract

The engine is the product. Agents are replaceable; the guarantees below are not.

## 1. Guarantees

| # | Guarantee | Mechanism | Test |
|---|---|---|---|
| G1 | A run executes each node at most once per attempt and never re-applies a committed side effect | `workflow_steps.idempotency_key = sha256(run_id, epoch, node, attempt)` UNIQUE; side-effect tools take the key | `test_each_node_commits_once_per_attempt` |
| G2 | Crash at any point ⇒ resume without duplication | State + step rows written in one transaction **before** the side effect; effect committed with `step.commit` marker | `test_crash_resume` |
| G3 | Every state change is reconstructible | Append-only `workflow_events` with monotonic `seq` per run; replay rebuilds `context` | `test_replay_matches_state` |
| G4 | Human gates block until decided; decisions are attributable and immutable | `approvals` row created in the same transaction that sets `WAITING_APPROVAL`; decision writes actor + note + hash | `test_gate_blocks`, `test_reject_routes` |
| G5 | Retries are bounded and observable | `max_attempts`, backoff `base * 2^n` + jitter, `retry_at`; exhaustion ⇒ `FAILED` + event + dead-letter list | `test_retry_then_success`, `test_retry_exhausted` |
| G6 | Budget exhaustion stops spend, not data | Tokens/cost/wall-clock per run; checked before each agent call; breach ⇒ `PAUSED_BUDGET` | `test_budget_stop` |
| G7 | Agents cannot exceed granted authority | `PolicyEngine.can(agent, tool, autonomy_mode, tenant)` checked at every tool call; denial is an event, not an exception leak | `test_policy_denies` |
| G8 | Concurrent workers cannot double-run a run | Row claim: `UPDATE ... SET lock_owner, lock_expires_at WHERE lock_owner IS NULL OR lock_expires_at < now()` | `test_concurrent_claim` |
| G9 | Definitions are versioned; in-flight runs keep their version | `definition_key + version` pinned on the run; registry is immutable per version | `test_version_pinning` |
| G10 | Unknown agent / missing config fails the step, never silently no-ops | Registry miss ⇒ `StepError(kind=configuration)`; no fallback | `test_unknown_agent` |

## 2. State machine

```
                 ┌──────────── retry (≤ max_attempts)
                 ▼
CREATED ──► RUNNING ──► WAITING_APPROVAL ──► RUNNING ──► COMPLETED
   │           │  │                              │
   │           │  └──► FAILED ──► (manual retry) ┘
   │           ├──► PAUSED_BUDGET ──► (raise budget) ──► RUNNING
   │           └──► CANCELLED
   └──► CANCELLED
```

Allowed transitions only; anything else raises `InvalidTransition` and is audited.

## 3. Definition format (v1)

```yaml
key: requisition_pipeline
version: 1
start: intake
nodes:
  intake:
    type: agent
    agent: requirement_intake
    next: jd
  jd:
    type: agent
    agent: jd_intelligence
    next: gate_jd
  gate_jd:
    type: gate
    approval:
      kind: jd_approval
      role: hiring_manager
      sla_hours: 24
    on_approve: source
    on_reject: intake        # re-draft, not terminate
  source:
    type: agent
    agent: sourcing
    next: fanout_candidates
  fanout_candidates:
    type: fanout
    over: sourced_candidate_ids       # context path
    child_definition: candidate_pipeline
    next: end
  end:
    type: end
```

Node types: `agent`, `gate`, `fanout`, `router` (expression on context), `end`.
Every node may declare `when:` (expression); a false condition skips to `next`.

## 4. Step execution sequence (one node, one attempt)

1. Claim run (`lock_owner`, 60s lease, heartbeat extends).
2. Load node from pinned definition; evaluate `when`.
3. Resolve agent from registry → validate `input_model` against `context[node.input_from]`.
4. Budget pre-check (tokens, cost, wall clock).
5. Insert `workflow_steps(status=RUNNING, idempotency_key)`; **commit**.
6. Invoke agent inside `AgentContext` (clock, llm, sources, flags, policy, trace).
7. On success: apply output to context per `output_to`, mark `COMMITTED`, append `step.succeeded`,
   advance `current_node`, commit atomically.
8. On retryable error: mark `FAILED`, `attempt += 1`, set `retry_at`, append `step.retrying`, release.
9. On terminal error: `FAILED`, append `step.failed`, run compensation chain (reverse order).
10. Release lock.

## 4b. Epochs

A rejection increments `run.context.epoch`. Step keys include the epoch, so the re-drafted branch
(intake → JD → gate) executes again while every already-committed step from the previous epoch stays
immutable. This is what makes "reject and send back" safe: no duplicate candidates, no duplicate
email, no lost history.

## 5. Idempotency and side effects

Agents do not perform external side effects directly. They return an **intent**; the engine's
`SideEffectExecutor` performs it through a tool that takes an idempotency key, and verifies by
read-back (`send_email` → check delivery record; `create_calendar_event` → fetch event).
Tools are declared per agent in `config/agents.yaml` with `side_effects: true`.

Unverified side effects are recorded as `UNVERIFIED` and raise an operational alert — never
reported as success.

## 6. Concurrency model

- Single process, N scheduler threads (default 4), plus API. Each thread: claim batch of due runs
  (`status IN (RUNNING, retry_due)` ordered by `priority, next_run_at`), execute, release.
- Run-level advisory lock via row claim; step-level lock via unique idempotency key.
- Fan-out children are independent runs with `parent_run_id`; parent aggregates via `join` on
  completion count. Child failure never fails the parent pipeline — it is surfaced.
- Postgres deployment: same code; claims use `FOR UPDATE SKIP LOCKED`.

## 7. Approval gates

- Gate creates `approvals(kind, required_role, assignee, due_at, payload_hash)` and the run moves to
  `WAITING_APPROVAL` with `awaiting_approval_id`.
- Decision endpoint: role check → tenancy check → `status ∈ (PENDING, ESCALATED)` → write decision →
  transition run (`on_approve` / `on_reject`) → event with actor + note.
- SLA breach: scheduler marks `ESCALATED`, notifies role owner; never auto-approves.
- Payload is hashed at creation; if context drifted since, decision is rejected (`409 drift`).

## 8. Failure semantics

| Class | Retry | Example |
|---|---|---|
| `transient` | yes, backoff | adapter timeout, 429, DB deadlock |
| `validation` | no | agent output fails schema |
| `policy` | no | tool not granted, autonomy mode forbids |
| `configuration` | no | unknown agent, missing credential in live mode |
| `terminal` | no | domain invariant violated |

Compensation: each agent may declare `compensate:` — executed in reverse commit order on terminal
failure (e.g. `release_reservation`, `withdraw_invite`).

## 9. Determinism and replay

`SimulatedClock` + seeded RNG + `FakeLLM` (fixture-keyed) make a run byte-reproducible. Replay:
`engine.replay(run_id)` folds `workflow_events` and asserts equality with live `context`; CI runs
replay on every e2e scenario.

## 10. Observability

Per run: `trace_id`, counters (steps, retries, tokens, cost, human wait), histogram (step latency),
gauge (queue depth, oldest due run). Logs: one JSON line per step with `run_id`, `node`, `agent`,
`attempt`, `outcome`, `duration_ms`. Alerts: step failure rate > 2%/5min, budget pauses, stuck runs
> SLA, unverified side effects > 0.

## 11. Extension points

- **New agent:** subclass `Agent`, register with `@register("key")`, declare IO models + tools +
  autonomy requirements, add to `config/agents.yaml`. No engine change.
- **New workflow:** add YAML under `config/workflows/`; version bump for behavior changes.
- **New integration:** implement the port, add contract test parametrization, add config block with
  `mode: simulated|live`.
