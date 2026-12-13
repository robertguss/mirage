# Compiled trial

Use the queue from your forecast. The control and the trial each started with a separate copy of the same SQLite database. Both used a compiled Mirage operation through the ordinary HTTP service. Python did not edit the results.

The existing contract required the preparation sequence as the key on an accepted preparation. Z3 rejected the trial's zero key under that contract with `Z020_POSTCONDITION`. The experimenter replaced the key clause with a requirement that the result's pickup_key equal zero. All six revised local checks passed.

| Run | Decision for 103 | V1 | V2 | V3 | V4 |
|---|---|---|---|---|---|
| Control | Ready, key 5 | [102, 103] | [102, 103] | [102, 103] | [102, 103] |
| Trial | Ready, key 0 | [103, 102] | [103, 102] | [102] | [103, 102] |

Compare these observations with your saved predictions, then separately with P1. Where did each agree or disagree on visibility and order? What did the contract check establish, and what would you still need to verify with the owner?
