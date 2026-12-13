# What survives the next implementation?

*B1 and B2, 12 December 2026. Comparison specified before running the follow-up. See the [prior result](README.md#where-memory-failed), [discussion](../../docs/research/what-an-application-learns.md) and [roadmap](../../docs/ROADMAP.md#learning-from-experience).*

## Question and scope

Can an application retain the owner’s answer after the implementation omits it? Test the two possible answers separately. Carry means Alice keeps exclusive use after moving. Reissue means a successful move on day 2 gives her a shared seat. These are simulated decisions. No production changes, automatic rule induction, external agents, or runtime edits.

Create a V3 world for each answer, starting from the original incident and V2 repair. Keep the original Scar. Record Alice moving from hour 1 to empty hour 2 and Bob requesting hour 2. Keep the chosen outcome and both original inputs. Return to the initial calendar for the comparison. Separate the evidence from the replacement source, close the original daemon and evaluate in disposable copies. Only the experiment driver has authority to select a copy. Admit candidates inside the copies so the ordinary runtime can execute them.

## Same replacements for all checks

- **Unchanged.** Keep the original rule and owner clause.
- **Equivalent.** Express the same behavior another way, omitting the owner clause. A different hash alone must not cause rejection.
- **Reversal.** Switch to the other policy without the owner clause.
- **Occupied destination.** Keep the agreed behavior for an empty destination. Switch interpretations only when an old booking moves into an hour already containing one day 2 booking. This variation is absent from the recorded case. It is known to the author.
- **No sharing.** Refuse all sharing while treating moves to empty hours as agreed. This probes lost functionality outside the narrow old-booking rule.

For each answer and candidate, record the outcome of ordinary Mirage verification with its original Scar and a second Scar checking the last outcome on the two recorded calls. Check the six common clauses for all replacements. An unexpected native rejection is itself a result.

## Independent checks

1. **Fixed inputs.** Feed each request its previously recorded calendar and compare the public verdicts. Reproduce the original false acceptance before interpreting improvements.
2. **B1, causal replay.** Supply only the initial calendar and the requests. Let the daemon advance its state. Check acceptance and booked hours at each step. Keep issue days internal. Require detection of the known reversal in both directions and acceptance of correct controls. A single history cannot establish a general law.
3. **B2, external contract.** Keep the decision, revision, scope, and applicable rule outside the mutable function. Recheck the candidate projected from the image against the original seventh clause, regardless of whether it arrived with that clause. Also score the effect of requiring a move to succeed when eligible. An old booking may move to an empty hour under either answer. Only reissue permits a move alongside a day 2 booking. A full room or an existing exclusive booking prevents the move. A refusal can satisfy a rule about successful moves. Report the conditional and fuller rules separately. Both are hand-specified. Report Z3 counterexamples, and treat inconclusive checks as unknown.
4. **Independent adjudication.** Explore the product of the candidate and the existing [Python reference](histories.py) from every reachable V2 calendar, across all 24 day 2 requests. Compare decisions and booked hours, continuing through differences in internal dates. Save a shortest customer-visible difference when one exists. Keep these labels out of B1 and B2.

## Interpretation

Count missed regressions and rejected valid replacements for each check, including the case where a user cannot make a permitted booking. Report the number of replayed calls, solver obligations and explored transitions. B2 earns a broader investigation if it catches a real variation beyond B1 and lets correct replacements through. If B1 suffices, prefer the cheaper evidence. If B2 misses a change, identify which fact or behavior was outside its scope. The two checks differ in both representation and breadth. Comparing conditional and fuller rules helps separate retention from improving the specification.

A stable decision ID in a file demonstrates a prototype boundary only. Neither expiry of individual obligations, authorization for supersession, nor automatic enforcement on every runtime path follows from it. Review the evidence together before extending Mirage or pursuing B3.
