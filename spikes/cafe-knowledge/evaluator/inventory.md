# E1 · Shared inventory

**For the evaluator only.** This is the list of facts allowed in each release. The two accounts are manual transcriptions. The split, labels, candidate explanations and prompts are study design choices from the [protocol](../../../docs/research/application-knowledge-experiments.md). No reader needs that document.

## 1 · Ordinary operation

| ID | Allowed content | Basis |
|---|---|---|
| V1 | Customer | `mirage` in [views](../../cafe-handoff/pickup.ready.json) |
| V2 | Staff | `barista` in the same mapping |
| V3 | Customer | `original` in the same mapping |
| V4 | Customer | `plain` in the same mapping |
| Scope | Read the visible ticket numbers in each ready list in display order. The customer boards are alternatives viewed separately. Each observation uses a fresh disposable café. | [read_views and calibration](../../cafe-handoff/measure_impact.py) |
| P1 | Hypothetical pause. Ask the owner's question verbatim. No approval. A standing requirement to announce immediately and the preferred display order are both unknown. | [proposal](../../cafe-handoff/pickup.ready.json), [scenario](../../cafe-handoff/impact.md) and study brief. Unknown means unsupplied. |
| O1, O2 | Ordinary runs, no overrides. Include the ticket, phase, pickup_key and all four lists below. | [samples](../../cafe-handoff/results/impact.json) |
| H1, H2 | Consider each view independently. H1 shows a ticket exactly when its phase is Ready. H2 shows it exactly when its pickup_key is positive. Both fit O1 and O2 on each view. Other explanations remain possible. | Supplied candidates in the protocol. Check both predicates against O1 and O2. |
| Task | Give per-view reasoning with IDs, uncertainty and a useful next observation. | Study brief |

## 2 · New evidence only

Add O3–O6. In O3, O4 and O6 Python edited the result of a successful Mirage Prepare call before SQLite stored it. O3 changed only phase, O4 only key and O6 exchanged keys. O5 was unmodified. In each pair run both tickets were placed before preparation, then 101 was prepared before 102. Keep the first ticket's provenance explicit.

The new question supplies a queue with 101 Waiting at key 0, 102 already announced at Ready with key 4 and 103 about to be prepared under P1. Ask for visibility, order, evidence, revised explanations, potential conflicts and limits. The starting conditions follow [held_out](../../cafe-handoff/verify_impact.py). Three placements precede the first preparation, so 102 gets sequence 4. The question supplies no outcome.

### Observation ledger

The sample names index `samples` in the saved JSON. Each view cell is the complete observed list. A dash means an observed empty list. The first two rows belong to release 1 only.

| ID | Sample | Ticket / phase / key | V1 | V2 | V3 | V4 |
|---|---|---|---|---|---|---|
| O1 | waiting | 101 Waiting 0 | — | — | — | — |
| O2 | ready | 101 Ready 2 | 101 | 101 | 101 | 101 |
| O3 | phase_only | 101 Waiting 2 | — | — | 101 | — |
| O4 | key_only | 101 Ready 0 | 101 | 101 | — | 101 |
| O5 | two_ready | 101 Ready 3, 102 Ready 4 | 101, 102 | 101, 102 | 101, 102 | 101, 102 |
| O6 | reversed_keys | 101 Ready 4, 102 Ready 3 | 102, 101 | 102, 101 | 102, 101 | 102, 101 |

The JSON saves the **last** decision and every list. Reconstruct 101 in O5 and O6 from [calibration](../../cafe-handoff/measure_impact.py), [event numbering](../../cafe-handoff/cafe.py) and [the operation](../../cafe-handoff/cafe.mir). The first two placements use sequences 1 and 2. The preparations produce Ready with keys 3 and 4. The O6 override maps 3 to 4 and 4 to 3. Ticket 101's two decisions are derived from that procedure.

## 3 · Held back

Only after saving forecasts, give the common [reveal](reveal.md). Source the control and paused lists, result fields and contract checks from [verification](../../cafe-handoff/results/impact-verification.json) and the [driver](../../cafe-handoff/verify_impact.py). Compare `evidence_sha256` to the SHA-256 of the exact sample file before grading. Keep the view mapping, stored predictions, conflict labels and [grading key](answers.md) out of all reader releases.
