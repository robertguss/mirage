# D1.1 · Which parts of a café depend on “ready”?

*Plan before the trials. Follow-up to [the live handoff](README.md). No owner policy has been changed.*

**Question.** Can an agent ask one application-level question and get a specific prediction about a change spanning a Mirage operation, stored orders, the HTTP feed and web views?

- Give the operation a stable capability name, `pickup.ready`. Declare the bindings to the host, storage, HTTP routes and view probes by hand. Keep references to source alongside observations. A declaration locates a place to look. We want execution evidence about what the place does.
- First run ordinary waiting and ready tickets. Compare two explanations of visibility. One uses phase, the other tests whether the pickup key is positive. If the observations support both, keep the ambiguity.
- On disposable copies, intercept a successful preparation between Mirage and the host. Vary phase and pickup key independently. Use a separate two-ticket case to reverse positive keys without changing phase. Observe persisted values, API responses, visible ready numbers and their order in Chrome. Keep an unchanged control. These probes deliberately include combinations that the current contract excludes.
- Predict which views will show a freshly prepared ticket if a candidate keeps the phase Ready but assigns zero to its pickup key. For this hypothetical request, staff should still see it while customers should not. Use the measured single-ticket effects to forecast membership. Record predictions before exercising the candidate. Do not infer a universal sort rule from two positive keys.
- Check the candidate body with the existing postconditions first. If rejected, preserve that finding. Test a corresponding revised contract only in a fresh world. Exercise the actual compiled candidate with no interception and a different history, including an older ready ticket and a waiting ticket. Compare against the current operation with the same starting data. Check that earlier orders retain their meaning. Record disagreements with the proposed customer experience separately from prediction error.
- Test that a disconnected observer or changed source is reported as unknown or stale. Keep synthetic state separate from D1 and use no live customer data. No runtime changes, rollout, recall feature or automatic discovery claim.
