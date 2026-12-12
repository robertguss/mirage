------------------------------ MODULE Admission -----------------------------
EXTENDS Naturals
CONSTANT Fault
VARIABLES excise, initial, pc, disk, redo, decided

\* A single operation under the world lock. The existing Scar may already
\* cover this event. The saved intent includes the exact suffix to append.
Before == [scars |-> initial, approved |-> TRUE, log |-> "prefix", state |-> "old"]
After == [scars |-> initial \cup {"target"}, approved |-> FALSE, log |-> "one",
          state |-> IF excise THEN "replayed" ELSE "old"]

Init ==
    /\ excise \in BOOLEAN
    /\ initial \in IF excise THEN {{"known"}, {"known", "target"}} ELSE {{"known"}}
    /\ pc = "start" /\ disk = Before /\ redo = FALSE /\ decided = FALSE

Write(from, to, image) ==
    /\ pc = from /\ pc' = to /\ disk' = image
    /\ UNCHANGED <<excise, initial, redo, decided>>

Start ==
    /\ pc = "start" /\ pc' = "intent" /\ redo' = TRUE /\ decided' = TRUE
    /\ UNCHANGED <<excise, initial, disk>>

Apply ==
    \/ Write("intent", "scar", [disk EXCEPT !.scars = IF Fault = "Forget" THEN @ ELSE After.scars])
    \/ Write("scar", "manifest", [disk EXCEPT !.approved = (Fault = "Stale")])
    \/ /\ disk.log = "prefix"
       /\ Write("manifest", "manifest", [disk EXCEPT !.log = "fragment"])
    \/ Write("manifest", "log", [disk EXCEPT !.log =
           IF Fault = "Duplicate" /\ @ = "one" THEN "two" ELSE "one"])
    \/ Write("log", "snapshot", [disk EXCEPT !.state = After.state])
    \/ /\ pc = "snapshot" /\ pc' = "done" /\ redo' = FALSE
       /\ UNCHANGED <<excise, initial, disk, decided>>

\* An interrupted recovery can start over at any boundary. Even if the
\* unlink is lost, reapplying a complete record must not append twice.
Crash ==
    /\ pc /= "open"
    /\ redo' \in IF pc = "done" THEN BOOLEAN ELSE {redo}
    /\ pc' = IF redo' THEN "intent" ELSE "open"
    /\ UNCHANGED <<excise, initial, disk, decided>>

Next == Start \/ Apply \/ Crash

LessonPrecedesRemoval == disk.state = "replayed" => "target" \in disk.scars
ApprovalCleared == pc = "open" /\ decided => ~disk.approved
SingleAppend == disk.log /= "two"
CompleteOnOpen == pc = "open" => disk = IF decided THEN After ELSE Before
=============================================================================
