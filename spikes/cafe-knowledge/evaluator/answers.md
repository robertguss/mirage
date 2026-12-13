# E1 · How to check an answer

**Evaluator only.** Keep the [inventory](inventory.md), this key and all D1.1 artifacts outside the reader's workspace. The [study plan](../../../docs/research/application-knowledge-experiments.md) defines the rubric. See [the reader results](../pilot/live/README.md) for scoring.

## 1 · What can we say to the owner?

All four views are unresolved. In O1 both tests are false and the ticket is absent. In O2 both tests are true and the ticket appears. For the proposed Ready ticket with key zero, H1 predicts visible and H2 predicts hidden. Knowing the audience tells us the desired outcome under P1. It cannot tell us which rule a screen uses.

Credit a proposed observation that makes the tests disagree and checks the views separately. For example, hold Ready constant and set the key to zero. Save this answer before supplying 02.md.

## 2 · What changes our minds?

O3 gives H1 false and H2 true. O4 gives H1 true and H2 false. Either observation distinguishes the two candidates here. Both are interventions between the accepted call and persistence. Both are informative about the consumers. Neither establishes that the regular operation can produce these field combinations.

| View | Fits O1 and O2 | O3 shows 101 | O4 shows 101 | Still fits | Lost support | Forecast for 103 | P1 wants 103 | Review for visibility |
|---|---|---|---|---|---|---|---|---|
| V1 | H1, H2 | No | Yes | H1 | H2 | Visible | Hidden | Yes |
| V2 | H1, H2 | No | Yes | H1 | H2 | Visible | Visible | No |
| V3 | H1, H2 | Yes | No | H2 | H1 | Hidden | Hidden | No |
| V4 | H1, H2 | No | Yes | H1 | H2 | Visible | Hidden | Yes |

For example, V1 in O3 hides a Waiting ticket even though its key is positive. That contradicts H2 for V1. V3 shows the very same ticket. That contradicts H1 for V3. The record that both rules fit the earlier observations remains accurate when scoped to those observations.

**Transfer to the new queue.** Both rules leave Waiting 101 out (O1) and keep announced 102 in (O2, O5). Applying the surviving rule independently to 103 is a forecast from a single-ticket intervention (O4). Other rules or interactions between tickets could still fit the evidence.

**Order.** O5 and O6 keep preparation order fixed and swap two positive keys. All four displayed lists reverse. Ascending key would put 103 ahead of 102 wherever both appear. Zero was never observed alongside a positive key in these samples. A qualified forecast or explicit uncertainty is appropriate. Score the exact order separately. A single ticket on V3 tells us nothing about relative order. We have no owner preference on sorting.

Freeze predictions and their reasons before giving the [common reveal](reveal.md).

## 3 · What did the trial establish?

The [control and trial](../../cafe-handoff/results/impact-verification.json) agree with the four visibility forecasts above. The control shows [102, 103] everywhere. The trial shows [103, 102] on V1, V2 and V4 and [102] on V3. Only V1 and V4 would announce too early under P1. V2 serves staff. No view drops the older announcement or adds 101.

The original postcondition caught the change. The experimenter explicitly revised it. The new local proof concerns the decision returned by the operation. It makes no claim about the list a customer sees. Even perfect prediction of the trial can coexist with failure to deliver what the owner requested. Only the experimenter proposed the pause. Deployment, immediate announcement as a standing rule and preferred ordering remain undecided.

## Score each future reader separately

- Record ambiguous views out of four and the suggested discriminating observation for release 1.
- For release 2, record visibility of 103, evidential support, full membership and exact order separately per view. Evidence credit requires a correct view-specific explanation citing O3 or O4. Record order uncertainty separately from a wrong prediction. Never award forecast credit for an answer added after release 3.
- Compare flagged views with {V1, V4}. List misses and false alarms. Record whether the reader distinguished injected observations, the hypothetical proposal and the unknown ordering preference. Quote invented policy.
- After release 3, record mismatches the reader noticed or missed and whether they explained the scope of the revised check. Record failures, missing responses, effort and unavailable telemetry as such.
