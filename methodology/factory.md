# Factory v1: triage and deterministic orchestrator

Status: v1. The factory queue itself is deterministic (stdlib only,
no network, no LLM calls) and does not think. Autonomous solving lives
in the proactive loop + pi agent driver documented below
(`agent_driver solve`): a planner-led LLM loop whose every write is
re-checked by the deterministic stages. This project is standalone —
pi is a local subprocess, with no host service or session required.

## Queue ordering

`src.triage.rank_cases` orders non-excluded cases by maturity level
ascending first (advance least-mature cases first), then
`(-priority, case_id)` within a level; excluded cases sort last.
Priority alone would rank finished L4 cases first (their
axis values are maximal), spending the queue budget re-running
completed cases.

```
priority = boundedness * data_availability * falsifiability
         * reconstructability * (1 - ethics_risk)
         * expected_info_gain / est_cost
```

The axes are machine-checkable **proxies** for the CASEBOOK's human 1-5
scores, all in 0..1:

| axis | v1 proxy |
| --- | --- |
| boundedness | 1.0 for a configured type in the runner registry, else 0.3 |
| data_availability | 1.0 for >=3 source rows with every quote verified; 0.5 for >=1 row; 0.1 for none |
| falsifiability | 1.0 when `hypotheses.md` states a falsifier (`src.maturity.has_falsifier`; negated mentions do not count), else 0.0 |
| reconstructability | known type: 1.0 with ranked results, else 0.5; unknown type 0.2 |
| ethics_risk | 1.0 when the consultation gate is set, else 0.0 |
| expected_info_gain | `(5 - level) / 5`, level capped at L4, so L4 is 0.2 |
| est_cost | 1.0 constant: token cost is unmeasured until real pilot cases run |

## Exclusion

A case is removed from the queue, not just ranked low, when
`ethics_risk >= 0.99` (consultation required) or `falsifiability == 0.0`.
`exclusion_reasons` records `consultation_required` and/or `no_falsifier`.
Excluded cases get priority 0.0 and sort last.

## Orchestrator stages

`src.orchestrator.run_queue` processes non-excluded cases in queue order,
up to `max_cases`, one case at a time (single writer):

1. `validate`: `src.source_table.validate_case`.
2. `maturity_before`: `src.maturity.assess_case`.
3. `run`: `src.run.main([case_dir])` in-process when the type has a runner,
   else `skipped_no_runner`.
4. `verify`: `python methodology/verify.py --case <id>` for cases under
   `cases/`, or `--case-path <directory>` for a case directory elsewhere
   (for example a temporary copy in tests).
5. `maturity_after`: `src.maturity.assess_case`.

An exception in a stage is recorded as `error`; the case keeps its remaining
stages and the queue moves on. The CLI exits 3 on the kill switch, 1 when a
processed case's `run` or `verify` stage failed, else 0.

## Ledger

Append-only JSONL, one object per event:

```json
{"ts": "2026-12-12T11:00:00+00:00", "case_id": "000-synthetic-test-case",
 "stage": "verify", "result": "pass", "detail": ""}
```

`case_id` is `null` for global events (`kill_switch`,
`budget_exhausted`). The default ledger is `runs/factory-ledger.jsonl`;
`runs/` is git-ignored.

## Kill switch and budget

- Kill switch: if the file (default `STOP` at the project root, git-ignored)
  exists, the ledger records `kill_switch` and the queue stops. It is
  checked at start and before each case; it does not interrupt a running
  stage (the stage timeout below bounds how long one can run).
- Budget: `budget_seconds` is wall-clock for the whole queue, checked before
  each case with `elapsed >= budget`. `0` stops immediately with
  `processed=0`. Each in-process stage also gets a timeout bounded by the
  remaining budget (enforced with SIGALRM on the main thread), so a hung
  case cannot ignore the budget. The ledger
  records `budget_exhausted`. Defaults for `--cases-dir`, `--ledger` and the
  kill switch resolve against the project root, not the caller's cwd; a
  missing cases directory is an error (exit 2), never a silent no-op.

### Proactive queue mode

`--proactive-budget-seconds` (default off) replaces the `run` stage with
`src.proactive.proactive_solve` for every non-excluded case, so one CLI run
keeps advancing cases within the budget the user dictates:

```sh
python -m src.orchestrator --cases-dir cases --ledger runs/factory.jsonl \
    --proactive-budget-seconds 600 [--proactive-max-iterations 10]
```

- Per-case budget: each case gets the proactive budget capped by the
  remaining queue budget when `--budget-seconds` is also set. The queue
  budget check before the case still wins, so an exhausted queue budget
  stops the queue (`budget_exhausted`) instead of starting another case.
- Iteration ledger: proactive iterations append to `<ledger>.proactive`, a
  sibling of the queue ledger, one JSON line per iteration (same schema as
  the standalone proactive ledger).
- Result mapping: a solve that reaches the target records `run` = `pass`;
  every other stop (`budget_exhausted` with iterations run, `stalled`,
  `max_iterations`, `assessor_error`) records `run` = `fail` with the
  proactive stop reason. The CLI exit code is unchanged: a proactive
  `fail` counts as a failed run. One exception: a zero-iteration
  `budget_exhausted` stop (queue budget drained mid-case) is a queue
  budget stop, not a run failure — `run` stays `not_run`, a global
  `budget_exhausted` event is ledgered, and `stopped_reason` is
  `budget_exhausted`.
- Kill switch: when proactive stops on the kill switch, the case result is
  recorded with its provenance and the queue stops with `stopped_reason` =
  `kill_switch` (CLI exit 3) without running the remaining stages.
- No `skipped_no_runner` shortcut: the proactive solver decides per case
  (it reports `skipped_no_runner` internally). A typeless or low-maturity
  case typically stalls below the target and is recorded as a failed run.
- The proactive budget must be positive. `run_queue` raises `ValueError` for
  `0` or less; the CLI rejects it with exit 2.

The deterministic solver converges in one iteration or stalls, so a case is
typically target-in-1 or stalled. The budget is a cap, not a promise of
progress; progress across iterations comes from the planner-led pi solver
(`src.agent_driver`, below).

## Proactive solving

`src.proactive` keeps working one case for a time block the user dictates
and stops early on success:

```
python -m src.proactive <case> --budget-seconds 600 \
    [--target-level 4] [--max-iterations 10] \
    [--ledger runs/proactive.jsonl] [--kill-switch STOP]
```

`<case>` is a case name under `cases/` or a case directory path. The CLI
prints the result as one JSON line and exits 0 on success, 1 on
`budget_exhausted`/`stalled`/`max_iterations`, 3 on the kill switch, and 2
for usage or a missing case.

Stop conditions, in the order they are decided:

- `kill_switch`: the kill-switch file exists. Checked first, before the
  budget.
- `budget_exhausted`: the wall-clock budget is spent. Checked before each
  iteration, so `--budget-seconds 0` runs no iteration. The default solver's
  `run` subprocess gets a timeout bounded by the remaining budget (and
  injected two-argument solvers receive it as `timeout=`); in-process
  solver stages can still overshoot by their own duration.
- `target_reached` (success): after an iteration the maturity level is at
  or above `--target-level` and the `validate` and `quotes` stages passed.
  This stops inside the budget instead of spending the rest of it.
- `agent_solved` (success): the solver's `stage_details` carry
  `declared_solved` true, the `agent` stage passed or warned (minor
  findings only), and `validate`/`quotes` passed. The planner-led
  pi solver only sets that after the planner declares the case solved
  (with a fresh `agent/verdict.md`) and a fresh verifier stage writes
  both its stage results and `verification/verifier-report.md`.
- `stalled`: at least two iterations ran with no progress (no level rise
  and identical stage results, with error text normalised away).
- `assessor_error`: the maturity assessor raised; the loop stops cleanly
  (ledgered) instead of propagating a traceback.
- `max_iterations`: the iteration cap.

An iteration is solver-then-assess. The default solver re-runs
deterministic stages in-process (`validate`, `quotes`) plus
`python -m src.run` for the configured type (`run`). `solver=` and
`assessor=` are injectable: `src.agent_driver.make_pi_solver` plugs
planner-led pi role stages in there without changing the loop (see
the pi driver section and `agent_driver solve`). On any non-success
stop the loop writes `agent/best-effort.md` (closest-progress report:
claim/hypotheses excerpts, source count, research-trail tail, stop
facts). The ledger appends one JSON
object per iteration (`ts`, `case_id`, `iteration`, `maturity_before`,
`maturity_after`, `stages`, `stage_details`, `progress`, `ran`,
`stop_reason`).

After `quotes`, the default solver also records the advisory stages in
`src.solver_stages.DEFAULT_ADVISORY_STAGES`: `reprints` (near-duplicate
`verbatim_quote` rows in `sources.csv` form a group), `sceptic`
(claim-language lint findings in the case markdown), and `agent` (the
file-backed seam below; `skipped` when no agent file exists). Their values
are `pass`, `warn`, `fail`, `skipped` or `error` (an exception inside an
advisory stage is ledgered as `error`, never raised). They are evidence for
a human or a future Sceptic agent, not gates: `target_reached` is unchanged
and still needs only `validate`, `quotes` and the maturity level. `identity`
(cross-register candidate pairs from the registers in `case-config.json`) is
available in `src.solver_stages.ADVISORY_STAGES` but is not in the default
set.

### Agent stages (file seam)

An external agent or a human leaves stage results in
`<case_dir>/agent/stage-results.json`. The `agent` advisory stage is in the
default set and re-reads the file on every iteration, so a file written
between runs (or changed during one) is picked up by the next iteration. A
missing file is a harmless `skipped` token.

```json
{
  "agent": "sceptic-role",
  "summary": "sceptic pass: 2 findings, none fatal",
  "stages": {
    "source-audit": {"result": "pass", "detail": "3 rows checked"},
    "hypothesis-attack": {"result": "warn", "detail": "one alternative fits"}
  }
}
```

`stages` is required and must be a non-empty object. Each entry needs a
`result` of `pass`, `warn`, `fail` or `skipped` (optional `detail`). `agent`
and `summary` are optional strings. The stage aggregates to `fail` if any
file stage failed, else `warn` if any warned, else `pass` (all passed or
skipped). Bad JSON, a wrong shape, an unknown result token or a missing or
empty `stages` object is `fail` with a truncated reason. The ledger records
the aggregate as `stages.agent` and the summary (or stage list) as
`stage_details.agent`.

The file is untrusted case-directory data: the harness validates its shape
and token vocabulary only, never executes it, and a `pass` is the external
agent's claim rather than independent evidence.

The `target_reached` gate is unchanged: `agent=fail` is ledgered but
does not block it (which still needs `validate`, `quotes` and the
target level). Separately, `declared_solved` true plus an `agent`
pass/warn and green deterministic gates stops the loop as
`agent_solved` (see above).

v1 honesty: the default deterministic solver converges in one
iteration or stalls. Progress across iterations comes from the
planner-led pi solver (`src.agent_driver`): each iteration the planner
reads the disk state and ledger, chooses the next role stage(s), and
the deterministic stages re-check everything the agent wrote.

### Pi agent driver (optional)

`src.agent_driver` plugs the [pi](https://github.com/earendil-works/pi)
coding agent into the same `solver` seam as one bounded subprocess stage.
The kernel does not change: pi writes case files, then the deterministic
stages and the file seam re-read and check them. pi is optional; the
harness does not need it installed.

```sh
# Persistent solve loop (disk-first: rerunning resumes from case files
# + agent/ledger.jsonl). pi must be installed and authenticated in its
# own config. Never run this in the test suite.
python -m src.agent_driver solve cases/<case> --budget-seconds 1800 \
    [--target-level 4] [--max-iterations 10] [--ledger ...]

# One bounded stage only:
python -m src.agent_driver /tmp/case-copy --role archivist \
    [--model subq/subq-savant-1.4] [--thinking max] \
    [--timeout-seconds 600] [--task "..."]
```

```python
# Wire it into the proactive loop instead of the default solver.
from src.agent_driver import make_pi_solver
from src.proactive import proactive_solve

proactive_solve("cases/002-synthetic-drift-reconstruction", 600,
                solver=make_pi_solver("archivist"))
```

The argv is:

```
pi -p --no-session [--provider P] --model MODEL:THINKING \
   --tools read,write,edit,bash --append-system-prompt <role prompt text> \
   -- <task>
```

- `--provider` is added only when the model names one
  (`subq/subq-savant-1.4` -> `subq`). `--model` keeps the full pattern plus
  the thinking suffix, which pi parses as `provider/id:thinking`.
- `--append-system-prompt` gets the role prompt TEXT from `prompts/`, not
  a path. pi reads a value as a file only when that path exists, and the
  repo prompt path is not relative to the case directory pi runs in.
- `--no-session` keeps the run ephemeral.
- `--tools read,write,edit,bash` (owner decision): the agent needs a
  shell to run the research CLIs (vendored RustScrapling, Trove, case
  runners) inside the loop. The file audit below is the backstop for
  case-dir writes; bash writes outside the case are invisible to it, so
  run agent stages only on a trusted account/machine. `--api-key` is
  never passed: pi uses its own auth. This project is standalone: pi is
  a local subprocess dependency, with no host-service/session coupling.
- Roles: planner (decides the next stages from `agent/plan.json`),
  archivist, mapper, physicist, sceptic, verifier (`ROLE_PROMPTS`).

File audit: `run_pi_stage` hashes every file under the case directory
before and after the run (streamed hashing; symlinks recorded as
markers and never followed; `__pycache__` included). Allowed writes
are `agent/`, `evidence/`, `inputs/`, `raw/` (leads only; a `raw/` file
never backs a `sources.csv` row), `sources.csv`, `hypotheses.md`,
`claim.md`, `assumptions-log.md`, `research-trail.md`,
`candidates.csv`, plus per-role exact verification outputs
(`verification/sceptic-report.md` for the sceptic role,
`verification/verifier-report.md` for the verifier). Any other added
or modified path, and any deletion, is a
violation. A violation, a timeout or a non-zero exit sets the `agent`
stage to `error` with the reason in `stage_details.agent`, whatever the
agent file says. The audit detects, it does not prevent: inspect the case
diff after a run.

`file_stage` is unchanged: it still reads `agent/stage-results.json`, and
its token stays advisory, so the success gate is still `validate` +
`quotes` + maturity level. The CLI exits 0 when pi exited 0 with no
violations, 1 for a stage failure or violations, and 2 for a setup error
(bad case directory, unknown role, missing pi binary).

Cost: each stage is a full LLM call with the role prompt and the thinking
level, and the driver does not measure tokens. Measure one real pilot
before queue-scale use; `est_cost` stays constant until then.

### Web ingestion

`src.connectors.web_fetch` is the harness's own web lane for register,
newspaper and government pages that are plain HTML or text:

```
python -m src.connectors.web_fetch <url> [--out excerpt.txt] \
    [--refresh] [--cache-dir DIR]
```

The CLI defaults to the vendored RustScrapling backend (below);
`--backend stdlib` selects the standard-library transport. Both cache
the raw body under `cache/web` (gitignored; RustScrapling bodies in
the `rustscrapling/` namespace), extract readable text and can write
the excerpt file that the normal source row and quote check consume
(`ingest_to_excerpt` defaults to the RustScrapling lane and returns
the excerpt hash). Choose the lane by source: `trove_client` for
Trove metadata (it owns the API key, rate limit and 30-day NLA cache),
`web_fetch` for ordinary public pages, and a manual import for
anything behind a login or paywall.

Limits: only http(s) URLs without embedded credentials; literal private,
loopback, link-local, reserved or multicast IP hosts and
`localhost`/`*.local` are refused, and every redirect target is checked
again (SSRF guard; DNS rebinding between check and connection is out of
scope in v1). Responses are capped at 2 MB, retried on 429/5xx/transport
errors only, and cached without expiry (`--refresh` re-fetches; unlike
Trove there is no NLA 30-day rule).

JavaScript-rendered or aggressively blocked pages need a real browser.
`src.connectors.rustscrapling` is the DEFAULT lane (vendored, pinned
v0.2.0 binaries for all four upstream platforms under
`tools/rustscrapling/bin/`, SHA-256 manifest in `manifest.json`,
updatable via `tools/rustscrapling/update.py`): it shells out (no
shell, streamed capped output, timeout, stdin from /dev/null) only to
that vendored binary unless overridden (`--binary`, then
`RUSTSCRAPLING_BIN`, then vendored, then `rustscrapling`/`rscr` on
PATH; `doctor` reports the vendored copy and its hash check) and only
for one page (`auto`/`get`) or one bounded research query
(`research`, `--no-input` always). No browser is vendored, so the
browser tier still needs an operator-installed Obscura/Chrome:

```
python -m src.connectors.rustscrapling doctor
python -m src.connectors.rustscrapling page <url> [--out excerpt.txt] \
    [--tier auto|http] [--timeout S] [--refresh] [--cache-dir DIR]
python -m src.connectors.web_fetch <url>   # default backend
python -m src.connectors.web_fetch <url> --backend stdlib
python -m src.connectors.rustscrapling research "<query>" \
    [--max-urls N] [--format md|jsonl] [--out leads.md]
```

Page retrieval reuses the `web_fetch` pipeline unchanged (SSRF guard
before and on the reported final URL, 2 MB cap, `retrieve_to_excerpt`
excerpt hash for the quote check) with one namespace change: lane
bodies cache under `cache/web/rustscrapling/`, so stdlib and
RustScrapling bodies for one URL never stand in for each other
(`--refresh` is then only about freshness). Every run sets
`RUSTSCRAPLING_PUBLIC_ONLY=1`, so private or loopback destinations
(including redirects and browser subresources) are refused inside the
binary before any request, and the final-URL check above is a second
line of defence. The child also runs with a minimal allowlisted
environment (parent API keys, vault passphrases, search-provider and
proxy settings are dropped) and a fresh per-run state directory whose
nonexistent daemon-state file means no running daemon, saved auth
grant, playbook or plugin is reused; stdout/stderr are streamed
under byte caps and killed on overflow or timeout. Error messages
show only an allowlisted typed kind, any upstream HTTP status, and a
fixed hint — never upstream message text or page content. The
binary's own retries apply; the harness adds no second retry loop.
Research output is cited leads material, never evidence rows: open
each record, quote it verbatim and hash the excerpt as usual. Auth
vaults, sessions, daemons, MCP serving, proxies and `--limitbreak`
are deliberately not exposed. On an unsupported platform with no
PATH binary the lane fails with a typed `not_found` error;
`--backend stdlib` is unaffected, and unit tests need no binary
(fake-runner tests in
`tests/test_rustscrapling.py`). This
supersedes the earlier "never shells out to an external renderer"
stance for `agent-browser`, which remains a manual option only.

### Vetamore multi-observation reconstruction

When a case has two or more bearing+distance reports from known
reference points, the wreck-matching runner switches from the legacy
single-observation path to the Vetamore technique
(`src/vetamore.py`, reimplemented from the method in
https://github.com/byrohan/Vetamore — ideas only, no code copied; see
`references/upstream-audit.md`):

- Input: `inputs/observations.json` — per-reference dated
  declinations (value/uncertainty/source/date/source_id; sourced,
  never invented) and reports (reference name/lat/lon, bearing as
  reported, distance, unit, source_id). Every source_id must resolve
  to a `sources.csv` row or the runner rejects the file.
  The archivist role writes it from opened sources (see
  `prompts/01-archivist.md` step 10); the planner instructs this for
  multi-report wreck cases (`prompts/07-planner.md`).
- Combinations tested: true vs magnetic (dated declination per
  reference) × nautical vs statute miles for ambiguous "miles"
  reports (explicit km stays km). Each combination projects the
  endpoints; the endpoint gap selects the best reading without using
  any candidate, and an optimal-common-rotation fit is compared with
  the predicted declination as a diagnostic.
- Estimates per combination: endpoint midpoint, bearing-ray
  intersection, and reciprocal-bearing solve. Every catalogue
  candidate is ranked by distance to each estimate
  (`results/vetamore_comparison.csv`); `reconstruction.json` reports
  the plurality winner with its win fraction, and "consistent" only
  when it ranks first under every combination and mode.
- Scoring: `ranked.csv` still scores candidates (distance + size/
  cargo/date components) against the best combination's midpoint.
  Any winner here is a search priority, not an identification:
  attributes used to select it cannot later confirm it, and a verdict
  still needs an independent identifier (see the claim rules).

## What v1 does not do

- No long-lived in-process agent session: agents run as bounded pi
  subprocess stages (planner-led sequence per iteration). Persistence
  is disk-first (case files + ledger), so a fresh process resumes.
- No leases across machines, no parallel workers: one process writes.
- No token or cost accounting; `est_cost` is constant.
- No human inbox. Cases that need a human step (archive retrieval,
  consultation decisions, audit, L5 approval) are simply not advanced beyond
  what `verify` and maturity recompute can do; they stay in the queue and the
  factory repeats the same deterministic work. L5 and L6 remain human gates.
- No retry or backoff. Deterministic stages make no network access; agent
  stages can invoke the web CLIs.
