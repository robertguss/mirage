------------------------- MODULE CrashConsistency ---------------------------
EXTENDS Naturals
CONSTANT Fault
VARIABLES op, pc, disk, undo, ack, decision

\* One locked operation on a valid world. "offline" is the first commit,
\* "commit" replaces an existing checkpoint with a distinct new snapshot.
\* Each atomic rename can leave either adjacent image. The append can tear.
Before ==
    [manifest |-> [version |-> 2, active |-> "B", cand |-> "C", approved |-> TRUE,
                   saved |-> IF op = "offline" THEN "NONE" ELSE "A"],
     current |-> 20, previous |-> IF op = "offline" THEN 0 ELSE 10,
     wal |-> "prefix"]

After ==
    IF op = "rewind" THEN
        [manifest |-> [version |-> 3, active |-> "A", cand |-> "A", approved |-> FALSE, saved |-> "NONE"],
         current |-> 10, previous |-> 10, wal |-> "prefix+rewind"]
    ELSE
        [manifest |-> [version |-> 3, active |-> "C", cand |-> "C", approved |-> TRUE, saved |-> "B"],
         current |-> IF op = "offline" THEN 20 ELSE 30, previous |-> 20, wal |-> "prefix+commit"]

Init ==
    /\ op \in {"commit", "offline", "rewind"}
    /\ pc = "begin" /\ disk = Before /\ undo = FALSE /\ ack = FALSE /\ decision = "old"

Write(from, to, image) ==
    /\ pc = from /\ pc' = to /\ disk' = image
    /\ UNCHANGED <<op, undo, ack, decision>>

Publish ==
    \/ /\ pc = "begin" /\ pc' = "undo" /\ undo' = TRUE
       /\ UNCHANGED <<op, disk, ack, decision>>
    \/ Write("undo", "previous", [disk EXCEPT !.previous = After.previous])
    \/ /\ pc = "previous" /\ pc' = "snapshot"
       /\ disk' = [disk EXCEPT !.current = After.current]
       /\ undo' = (Fault /= "EarlyClear")
       /\ ack' = (Fault = "EarlyAck")
       /\ UNCHANGED <<op, decision>>
    \/ Write("snapshot", "manifest", [disk EXCEPT !.manifest = After.manifest])
    \/ Write("manifest", "torn", [disk EXCEPT !.wal = "fragment"])
    \/ Write("torn", "wal", [disk EXCEPT !.wal = After.wal])
    \/ /\ pc = "wal" /\ pc' = "unlinked" /\ undo' = FALSE /\ decision' = "either"
       /\ UNCHANGED <<op, disk, ack>>
    \/ /\ pc = "unlinked" /\ pc' = "published" /\ decision' = "new"
       /\ UNCHANGED <<op, disk, undo, ack>>
    \/ /\ pc = "published" /\ pc' = "returned" /\ ack' = TRUE
       /\ UNCHANGED <<op, disk, undo, decision>>

\* Power loss before the directory sync may resurrect the undo name.
\* A crash during any restore step starts recovery again from the same record.
Crash ==
    /\ pc /= "open"
    /\ undo' \in IF pc = "unlinked" THEN BOOLEAN ELSE {undo}
    /\ pc' = IF undo' THEN "recover" ELSE "open"
    /\ UNCHANGED <<op, disk, ack, decision>>

Restore ==
    \/ Write("recover", "restore_previous",
             [disk EXCEPT !.previous = IF Fault = "LostPrevious" THEN @ ELSE Before.previous])
    \/ Write("restore_previous", "restore_snapshot", [disk EXCEPT !.current = Before.current])
    \/ Write("restore_snapshot", "restore_manifest", [disk EXCEPT !.manifest = Before.manifest])
    \/ Write("restore_manifest", "restore_wal",
             [disk EXCEPT !.wal = IF Fault = "SkipTruncate" THEN @ ELSE Before.wal])
    \/ /\ pc = "restore_wal" /\ pc' = "open" /\ undo' = FALSE
       /\ UNCHANGED <<op, disk, ack, decision>>

Next == Publish \/ Crash \/ Restore

Pair(image) == <<image.manifest, image.current, image.previous>>
CheckpointAtomic == pc = "open" => Pair(disk) \in {Pair(Before), Pair(After)}
LogMatchesCheckpoint == pc = "open" => disk.wal = IF disk.manifest = Before.manifest
                                                 THEN Before.wal ELSE After.wal
PublicationOrder == pc = "open" => /\ ~undo
                                  /\ (decision = "old" => disk = Before)
                                  /\ (decision = "new" => disk = After)
AcknowledgedSurvives == (pc = "open" /\ ack) => disk = After
=============================================================================
