# Can a free retry cost you your next build?

This small experiment exercises [H38](../../docs/hypotheses.md) through the existing Mirage CLI. It compares an old program with four possible edits, including leaving it unchanged. It also derives a postcondition from the old program and asks Z3 to check it. The [research note](../../docs/research/change-contracts.md) explains why this matters for agent-authored services.

## Run it

Use Rust with Cargo, Python 3.10+ and a Z3 executable on `PATH`. The following commands run from the repository root. The first builds `mirage` and uses a temporary directory for all generated programs. The second only reads the archived pilot data.

```sh
python3 spikes/change-contracts/run.py
python3 spikes/change-contracts/recount.py
```

With `uv`, a pinned Z3 executable can be supplied for one run.

```sh
uv run --no-project --with z3-solver==5.5.0.0 python spikes/change-contracts/run.py
```

Both scripts emit JSON and exit nonzero on discrepancies. No model calls or running service are required.

## The ticket

A project has two fresh build starts per window. In the old version, a successful start marks the project eligible for a retry, but the scheduler declines every retry. Enable **one free retry** of the latest admitted build. The retry rights do not stack. A rejected fresh request keeps any outstanding right. Reset starts a new window and clears the right. Fresh start decisions must stay identical to the old version for every sequence of requests.

We explicitly support importing a project with two credits and an outstanding retry. This is a synthetic case, such as an account whose credits were restored after an outage. Normal operation from a new window cannot reach it. Whether to honor this right is a product decision.

[The scheduler](quota.mir) has one typed hole. [The harness](run.py) verifies its type, substitutes each expression, runs `check --z3 --audit-rules`, then calls `eval` for each of six states and three events. Only the boolean decision to start a build is observable. Credits in the JSON witnesses are diagnostic.

| Fill for `?rerun` | From a new window | From the imported account | Z3 with inferred rule | Z3 with both rules |
|---|---|---|---|---|
| `unchanged` declines everything on Retry | Fresh → Retry | Retry | Pass | Reject |
| `charged` starts a retry and debits a credit if available | Fresh → Retry → Fresh | Fresh → Retry → Fresh | Reject | Reject |
| `assumes_spent` requires a prior debit | Pass | Retry | Pass | Reject |
| `free` honors the right and keeps the balance | Pass | Pass | Pass | Pass |

Each failing sequence is one shortest witness. All four versions pass the original Z3 checks, kill all three generated mutants and produce identical full decisions for every one of the 12 same-state Fresh and Reset cases. That last property holds by construction because the hole is inside Retry. The result demonstrates a logical gap in a one-step test. These four hand-built variants give no estimate of how often models make the mistake.

## What the machine infers

1. Group the six old states by the sequence of start decisions that any future mix of Fresh and Reset would reveal. [Partition refinement](https://ptolemy.berkeley.edu/projects/embedded/eecsx44/lectures/Fall2014/wk2-lec2-fsm-minim.pdf) starts with one group and splits it by the immediate output and successor group for each protected event. Stop when the partition is stable.
2. The first Fresh distinguishes zero credits from the rest. A second Fresh distinguishes one from two. Eligibility never influences a protected decision. There are three groups, each containing two states.
3. For all 36 pairs of input state and possible successor, compare the successor's group with the group reached by the old Retry. Search the three nonempty subsets of the two named fields for an **exact** description of this relation by field equality. If none works, the harness stops. Here it emits the first line below. The second line is supplied by the experiment designer.

```text
ensures e != Event::Retry || result.remaining == q.remaining
ensures e != Event::Retry || (result.start == q.retry && !result.retry)
```

Preserving a future opportunity follows from the declared observation and protected events. Choosing which events to protect and who deserves a retry requires intent. For this one edit, a developer could also have written both lines directly. That is a useful comparison for a larger trial.

## Checking whole histories

[The separate Mirage monitor](promise.mir) consumes the previous obligation, event and **old** start decision. It cannot read the candidate's internal state. The harness explores tuples of (old quota, candidate quota, obligation) breadth first, starting separately from each agreed initial state. On every edge it compares the candidate's start decision with the monitor's required decision. Each version advances its own state, including after an intentional difference.

A tuple determines all future behavior in this deterministic model. Once every reachable tuple has been expanded, longer histories contribute no new edges. At most `6 × 6 × 2 = 72` tuples exist. The free version reaches five tuples and 15 transitions from a new window, seven tuples and 21 transitions from the import. The check covers all finite histories from those roots under this abstraction. Scheduling, timing, retries of messages in transit and actual job execution are outside it.

The monitor, state bounds, candidate set and second law are hand-written. Python orchestrates the experiment, enumerates states and derives the first law. Mirage compiles and executes the scheduler and monitor, checks the original and strengthened contracts, and runs the rule audit. This is a research prototype outside the commit path.

## Reading the recount

[`recount.py`](recount.py) reads the Spike 01 summary and all 90 Pilot v3 mutation records. It checks each trajectory against the archived summary and reports two sensitivity analyses for `clean_shipped`. One excludes any recorded prior-case recurrence. The other first removes the five IDs excluded in [the shock audit, §2.1](../../docs/audits/spike-09-pilot-v3-audit.md). Applying those exclusions to non-shock versions is exploratory. A0 had no comparable prior-case history and has no value for those measures.
