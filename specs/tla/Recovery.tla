----------------------------- MODULE Recovery ------------------------------
EXTENDS RecoveryRules
CONSTANT Fault
VARIABLES current, previous, reopened, commits
vars == <<current, previous, reopened, commits>>

Init ==
    /\ current = [action |-> "INIT", version |-> 0, active |-> "A", live |-> "A",
                  cand |-> "A", fuzz_ok |-> FALSE, disk |-> "x", mem |-> "x",
                  saved |-> "NONE", snap |-> "NONE", has_prev |-> FALSE]
    /\ previous = current
    /\ reopened = FALSE
    /\ commits = 0

Move(r) ==
    /\ previous' = current
    /\ current' = r
    /\ reopened' = IF r.action = "RESTART" THEN TRUE
                   ELSE IF r.action \in {"COMMIT", "REWIND"} THEN FALSE ELSE reopened
    /\ commits' = IF r.action = "COMMIT" THEN commits + 1 ELSE commits

Next ==
    LET r == current IN
    \/ \E p \in {"A", "B", "C"} :
          Move([r EXCEPT !.action = "STAGE", !.cand = p, !.fuzz_ok = FALSE])
    \/ Move([r EXCEPT !.action = "FUZZ_PASS", !.fuzz_ok = TRUE])
    \/ \E x \in {"x", "y"} :
          Move([r EXCEPT !.action = "TX", !.disk = x, !.mem = x])
    \/ /\ r.fuzz_ok /\ commits < 2
       /\ Move([r EXCEPT !.action = "COMMIT", !.version = @ + 1,
                !.has_prev = TRUE, !.saved = r.active, !.snap = r.disk,
                !.active = r.cand, !.live = r.cand])
    \/ Move([r EXCEPT !.action = "RESTART", !.live = r.active, !.mem = r.disk])
    \/ /\ r.has_prev
       /\ LET restored == IF reopened /\ Fault = "Overwrite" THEN r.mem ELSE r.snap IN
          Move([r EXCEPT !.action = "REWIND", !.version = @ + 1,
                !.active = r.saved, !.cand = r.saved,
                !.live = IF reopened /\ Fault = "Stale" THEN r.live ELSE r.saved,
                !.disk = restored, !.mem = restored, !.has_prev = FALSE,
                !.snap = "NONE", !.saved = "NONE", !.fuzz_ok = FALSE])

LiveAgreement == Consistent(current)
CheckpointRestored == current.action = "INIT" \/ RecoveryStep(previous, current)
=============================================================================
