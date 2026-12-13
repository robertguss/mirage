--------------------------- MODULE RecoveryRules ---------------------------
EXTENDS Naturals

\* Shared by the finite recovery model and the observed Rust trace checker.
\* The saved pair is the checkpoint at the *most recent* successful commit.
Consistent(r) ==
    /\ r.live = r.active
    /\ r.mem = r.disk
    /\ IF r.has_prev THEN r.saved /= "NONE" /\ r.snap /= "NONE"
                     ELSE r.saved = "NONE" /\ r.snap = "NONE"

RecoveryStep(a, b) ==
    /\ b.version = a.version + (IF b.action \in {"COMMIT", "REWIND"} THEN 1 ELSE 0)
    /\ CASE b.action = "COMMIT" ->
              /\ a.fuzz_ok /\ b.active = a.cand /\ b.cand = b.active
              /\ b.fuzz_ok /\ b.has_prev /\ b.saved = a.active
              /\ b.snap = a.disk /\ b.disk = a.disk
         [] b.action = "REWIND" ->
              /\ a.has_prev /\ ~b.has_prev /\ ~b.fuzz_ok
              /\ b.active = a.saved /\ b.cand = a.saved /\ b.disk = a.snap
         [] OTHER ->
              /\ b.active = a.active /\ b.saved = a.saved /\ b.snap = a.snap
              /\ b.has_prev = a.has_prev
              /\ (b.action \in {"TX", "EXCISE", "SET_STATE", "RESET_STATE"} \/ b.disk = a.disk)
              /\ (b.action \in {"STAGE", "ROLLBACK_DRAFT"} \/ b.cand = a.cand)
              /\ (b.action \in {"STAGE", "ROLLBACK_DRAFT", "FUZZ_PASS", "ADMIT_SCAR", "EXCISE"}
                  \/ b.fuzz_ok = a.fuzz_ok)
=============================================================================
