# D1.1 · What would change if a drink became ready before we announced it?

*12 December 2026 · [Plan](impact-protocol.md) · [Capability](pickup.ready.json) · [Evidence and predictions](results/impact.json) · [Independent run](results/impact-verification.json)*

**The original board and both replacements behaved identically in D1. They disagreed as soon as “ready for staff” and “announce to customers” became separate decisions.** The change exposed a connection between an operation, two database tables, the HTTP feed and four views. We can now ask about those connections from one place.

Try the saved query from the repository root. Only Python 3.10+ is needed.

```sh
python3 spikes/cafe-handoff/impact.py pickup_key
python3 spikes/cafe-handoff/impact.py phase --json
```

## One example

Imagine a barista finishes a drink but wants to pause new public announcements. Existing ready orders should stay visible. We chose this hypothetical requirement to test the disagreement. No owner approved a change to the café.

Order 101 is waiting and 102 is already on the board. Preparing 103 normally sets its phase to Ready and gives it pickup key 5. A trial operation returns Ready with key 0 instead. We recorded predictions about whether each view would show 103 before running the compiled trial. We measured order separately.

| View | Current café | Prediction for 103 | Trial in Chrome | Requested behavior |
| --- | --- | --- | --- | --- |
| Barista ready lane | 102, 103 | Show | 103, 102 | Show |
| Original public board | 102, 103 | Hide | 102 | Hide |
| Public board built with the image | 102, 103 | Show | 103, 102 | Hide |
| Public board built with the ordinary API and SQLite | 102, 103 | Show | 103, 102 | Hide |

The trial confirmed the four visibility predictions and missed the hypothetical goal on **both replacement boards**. Key zero even moved the unannounced drink ahead of the older ticket. Order 102 stayed visible everywhere. Order 101 stayed out of the ready lists. All three public implementations were tested individually against the same Mirage service in each condition.

The original host selects tickets by positive pickup key. Both fresh agents independently used the Ready phase to select tickets and the key for ordering. Every accepted transition in D1 kept those signals aligned. Neither agent had received a requirement to handle the proposed split.

## What the prototype knows

1. **Declared by us.** [pickup.ready.json](pickup.ready.json) gives the capability a stable name, points to Coffee and the Prepare action, identifies the SQLite tables and HTTP route, and lists the views and how to read their numbers. The mapping uses existing technology. It contains no copies of the implementations.
2. **Observed.** [The measurement driver](measure_impact.py) checks the POST response, current order, last stored event and GET response against the decision supplied to the host. It watches which views request the feed and reads the visible numbers in Chrome. The original board uses server rendering. The barista and replacement pages fetch JSON.
3. **Inferred within a small set of alternatives.** Ordinary waiting and ready samples fit both visibility rules. In disposable worlds we vary just phase or just key after a successful Mirage call and before persistence. We also swap two positive keys. The resulting observations distinguish phase from positive key for membership. Swapping positive keys reverses order in all four views. These probes intentionally go outside today's valid outputs.
4. **Proposed by us.** Whether staff and customers should see 103 is a policy question. The [query](impact.py) compares the predicted observations with the proposed intent. It can point to specific consumers for review even when a local field change leaves their visibility behavior untouched.

The inference covers two candidate explanations. Other predicates could fit this evidence. The forecast tests whether the measured single-ticket behavior transfers to a mixed queue and a real producer. It does not predict arbitrary future behavior. The query checks local file hashes and recomputes predictions from saved observations. It cannot attest to a remote deployment, find undeclared consumers or guarantee complete coverage.

## What the formal check caught

[Verification](verify_impact.py) first tried the new implementation under the existing contract. Mirage rejected it with `Z020_POSTCONDITION`. The trial then explicitly replaced the clause requiring the preparation sequence with one requiring zero. All six revised clauses passed. We checked the verified hash against the operation in the disposable image. The verified operation was executed through the normal HTTP host without intercepting its result. A control used the original operation and an identical copy of SQLite.

The revised operation did precisely what its contract said. Whether the replacement boards would hide the drink was outside that contract. No code or contract in the original café changed.

## Reproduce

The following commands check the archived answers from the repository root. The browser tests require Cargo, uv and Chrome. Use `D1_BROWSER=chromium` with Playwright's Chromium.

```sh
python3 spikes/cafe-handoff/test_impact.py
uv run --no-project --with playwright==1.66.0 --with z3-solver==5.5.0.0 python spikes/cafe-handoff/measure_impact.py | diff - spikes/cafe-handoff/results/impact.json
uv run --no-project --with playwright==1.66.0 --with z3-solver==5.5.0.0 python spikes/cafe-handoff/verify_impact.py | diff - spikes/cafe-handoff/results/impact-verification.json
```

The [fast controls](test_impact.py) check the evidence hash, simulate a stale board and disconnect an observer by removing all its ticket readings. An uninformative observer is marked unknown. The verification command reads the saved measurement file. Both full runs reproduced their respective JSON outputs.

## What should belong in the image?

My proposed boundary is the relationship an agent would otherwise have to guess. An order can be prepared, announced and collected. A customer view consumes announcements. A staff view consumes preparation. Today the café gives them the same timing. The distinction only earned its place when a realistic request made it observable.

This is a Python experiment alongside Mirage. It has no native capability registry. Before committing to one, test whether an agent handed the capability, its evidence and a concrete change can identify the affected consumers more accurately than an agent with the same facts in the repository. The [D2 proposal](../../docs/research/mirage-in-practice.md) is a place to test that.
