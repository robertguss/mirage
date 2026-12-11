--------------------------- MODULE OrganismLifecycle ---------------------------
(***************************************************************************)
(* Formal TLA+ safety specification of Mirage's Living Organism lifecycle  *)
(* and Two-Sector State architecture (Track A, Step 1).                    *)
(*                                                                         *)
(* Grounds and audits:                                                     *)
(*   - crates/mirage-world/src/cas.rs (CAS swap/fuzz/commit/rewind)        *)
(*   - spikes/09-antifragile-organism/mirage-host/src/shadow.rs            *)
(*     (ExploitReceipt Scar admission, anti-toxic gate, retro-WAL rewind)  *)
(*   - Wave 2/3 Two-Sector State & Causal Tweezers (`mirage excise`, H40)  *)
(*                                                                         *)
(* Key safety laws checked exhaustively by TLC:                            *)
(*   1. NoScarViolatingCommit  : Commit never installs code breaking any   *)
(*                               already-committed Scar (catches current   *)
(*                               cas.rs stale fuzz_passed_hashes race).    *)
(*   2. ZeroAutoimmunity       : Non-danger toxic Scars never enter        *)
(*                               committed_scars (Matzinger danger gate).  *)
(*   3. NoUncommittedScarLeak  : Draft-only Scars from rolled-back code    *)
(*                               never contaminate committed_scars         *)
(*                               (Pilot v3 M | neon | v7 bug).             *)
(*   4. ScarMonotonicity       : Committed Scars survive commit, rewind,   *)
(*                               excise, and crash forever.                *)
(*   5. RevocationMonotonicity : Sector-2 credential revocations survive   *)
(*      & NoRevokedTxExecuted    rewind/excise/crash (MORPH / 2610.00347). *)
(*   6. BudgetNonInflation     : Sector-2 external spend never decreases   *)
(*      & BudgetBounded          on rewind/excise/crash and stays capped.  *)
(*   7. BizStateMatchesWal     : Sector-1 reversible state always matches  *)
(*                               exact replay of surviving WAL entries.    *)
(*   8. ExcisePreservesIndependent & ExciseRemovesCausalCone               *)
(*                             : Surgical causal excision removes the      *)
(*                               exact forward read/write light cone and   *)
(*                               zero unrelated benign transactions.       *)
(***************************************************************************)
EXTENDS Integers, Sequences, FiniteSets

CONSTANTS
    Keys,
    Creds,
    MaxWalLen,
    MaxBudget,
    MaxCommits,
    MaxRewinds,
    MaxExcises,
    MaxCrashes,
    Bug

Progs == {"P0", "P1", "P2"}
Scars == {"S1", "S2", "SToxic"}
DangerScars == {"S1", "S2"}

IsDanger(s) == s \in DangerScars

(***************************************************************************)
(* Vulnerability relation:                                                 *)
(*   P0 (genesis)          : vulnerable to S1                              *)
(*   P1 (feature mutation) : still vulnerable to S1, introduces S2         *)
(*   P2 (hardened)         : immune to both S1 and S2                      *)
(*   SToxic (false positive): triggers on all programs, fails IsDanger     *)
(***************************************************************************)
Breaks(p, s) ==
    CASE s = "S1"     -> p \in {"P0", "P1"}
      [] s = "S2"     -> p = "P1"
      [] s = "SToxic" -> TRUE
      [] OTHER        -> FALSE

Bugs == {
    "none",
    "stale_scar_fuzz",
    "uncommitted_scar_leak",
    "toxic_scar",
    "rewind_unrevoke",
    "rewind_remint_budget",
    "rewind_drops_scar",
    "excise_drops_independent",
    "excise_misses_dependent"
}

ASSUME Bug \in Bugs
ASSUME Keys /= {} /\ Creds /= {}
ASSUME MaxWalLen >= 2 /\ MaxBudget >= 1 /\ MaxCommits >= 0
ASSUME MaxRewinds >= 0 /\ MaxExcises >= 0 /\ MaxCrashes >= 0

VARIABLES
    \* Code & staging (active/prev are durable; cand/fuzz/draft are volatile)
    active_prog,
    prev_prog,
    has_prev,
    cand_prog,
    fuzz_passed,
    fuzz_prog,
    fuzz_scars,
    draft_scars,

    \* Durable Immune Memory (Sector 2 - monotonic)
    committed_scars,
    prev_scars_snap,
    justified_scars,
    ever_committed_scars,

    \* Sector 1 - Reversible Business State & WAL
    base_biz_state,
    biz_state,
    wal,
    prev_biz_snap,

    \* Sector 2 - Forward-Only Authority & Entropy Ledger
    revoked_creds,
    prev_revoked_snap,
    ever_revoked,
    spent_budget,
    prev_budget_snap,
    ever_spent_budget,

    \* Finite-model action bounds
    commits_done,
    rewinds_done,
    excises_done,
    crashes_done,

    \* History bits for non-vacuous violation detection
    bad_commit,
    revoked_tx_executed,
    dropped_indep_benign,
    kept_tainted_dep

vars == <<
    active_prog, prev_prog, has_prev,
    cand_prog, fuzz_passed, fuzz_prog, fuzz_scars, draft_scars,
    committed_scars, prev_scars_snap, justified_scars, ever_committed_scars,
    base_biz_state, biz_state, wal, prev_biz_snap,
    revoked_creds, prev_revoked_snap, ever_revoked,
    spent_budget, prev_budget_snap, ever_spent_budget,
    commits_done, rewinds_done, excises_done, crashes_done,
    bad_commit, revoked_tx_executed, dropped_indep_benign, kept_tainted_dep
>>

(***************************************************************************)
(* Pure helper operators for WAL replay and forward causal light cone      *)
(***************************************************************************)
RECURSIVE SumKeyFrom(_, _, _)
SumKeyFrom(seq, i, k) ==
    IF i > Len(seq) THEN 0
    ELSE (IF seq[i].key = k THEN seq[i].delta ELSE 0) + SumKeyFrom(seq, i + 1, k)

RecomputeBiz(base, seq) ==
    [k \in Keys |-> base[k] + SumKeyFrom(seq, 1, k)]

RECURSIVE ConeFrom(_, _, _, _)
ConeFrom(seq, i, excised, tainted) ==
    IF i > Len(seq) THEN excised
    ELSE IF seq[i].key \in tainted \/ seq[i].dep_key \in tainted
         THEN ConeFrom(seq, i + 1, excised \cup {i}, tainted \cup {seq[i].key})
         ELSE ConeFrom(seq, i + 1, excised, tainted)

CausalCone(seq, idx) ==
    ConeFrom(seq, idx + 1, {idx}, {seq[idx].key})

RECURSIVE FilterWal(_, _, _)
FilterWal(seq, i, drop_set) ==
    IF i > Len(seq) THEN <<>>
    ELSE IF i \in drop_set
         THEN FilterWal(seq, i + 1, drop_set)
         ELSE <<seq[i]>> \o FilterWal(seq, i + 1, drop_set)

DropIndices(seq, drop_set) ==
    FilterWal(seq, 1, drop_set)

ZeroBiz == [k \in Keys |-> 0]

WalEntryType ==
    [key: Keys, dep_key: Keys, delta: {-1, 1}, exploit: BOOLEAN, scar: Scars \cup {"NONE"}]

(***************************************************************************)
(* Initial state                                                           *)
(***************************************************************************)
Init ==
    /\ active_prog = "P0"
    /\ prev_prog = "NONE"
    /\ has_prev = FALSE
    /\ cand_prog = "NONE"
    /\ fuzz_passed = FALSE
    /\ fuzz_prog = "NONE"
    /\ fuzz_scars = {}
    /\ draft_scars = {}
    /\ committed_scars = {}
    /\ prev_scars_snap = {}
    /\ justified_scars = {}
    /\ ever_committed_scars = {}
    /\ base_biz_state = ZeroBiz
    /\ biz_state = ZeroBiz
    /\ wal = <<>>
    /\ prev_biz_snap = ZeroBiz
    /\ revoked_creds = {}
    /\ prev_revoked_snap = {}
    /\ ever_revoked = {}
    /\ spent_budget = 0
    /\ prev_budget_snap = 0
    /\ ever_spent_budget = 0
    /\ commits_done = 0
    /\ rewinds_done = 0
    /\ excises_done = 0
    /\ crashes_done = 0
    /\ bad_commit = FALSE
    /\ revoked_tx_executed = FALSE
    /\ dropped_indep_benign = FALSE
    /\ kept_tainted_dep = FALSE

(***************************************************************************)
(* 1. Staging, Repairing, Fuzzing, Rolling Back, and Committing Candidates *)
(***************************************************************************)
StageCandidate(p) ==
    /\ p \in Progs
    /\ cand_prog = "NONE"
    /\ cand_prog' = p
    /\ fuzz_passed' = FALSE
    /\ fuzz_prog' = "NONE"
    /\ fuzz_scars' = {}
    /\ draft_scars' = {}
    /\ UNCHANGED <<
        active_prog, prev_prog, has_prev,
        committed_scars, prev_scars_snap, justified_scars, ever_committed_scars,
        base_biz_state, biz_state, wal, prev_biz_snap,
        revoked_creds, prev_revoked_snap, ever_revoked,
        spent_budget, prev_budget_snap, ever_spent_budget,
        commits_done, rewinds_done, excises_done, crashes_done,
        bad_commit, revoked_tx_executed, dropped_indep_benign, kept_tainted_dep
       >>

RepairCandidate(p) ==
    /\ p \in Progs
    /\ cand_prog /= "NONE"
    /\ p /= cand_prog
    /\ cand_prog' = p
    /\ fuzz_passed' = FALSE
    /\ fuzz_prog' = "NONE"
    /\ fuzz_scars' = {}
    /\ UNCHANGED <<
        active_prog, prev_prog, has_prev, draft_scars,
        committed_scars, prev_scars_snap, justified_scars, ever_committed_scars,
        base_biz_state, biz_state, wal, prev_biz_snap,
        revoked_creds, prev_revoked_snap, ever_revoked,
        spent_budget, prev_budget_snap, ever_spent_budget,
        commits_done, rewinds_done, excises_done, crashes_done,
        bad_commit, revoked_tx_executed, dropped_indep_benign, kept_tainted_dep
       >>

RollbackDraft ==
    /\ cand_prog /= "NONE"
    /\ cand_prog' = "NONE"
    /\ fuzz_passed' = FALSE
    /\ fuzz_prog' = "NONE"
    /\ fuzz_scars' = {}
    /\ draft_scars' = {}
    /\ UNCHANGED <<
        active_prog, prev_prog, has_prev,
        committed_scars, prev_scars_snap, justified_scars, ever_committed_scars,
        base_biz_state, biz_state, wal, prev_biz_snap,
        revoked_creds, prev_revoked_snap, ever_revoked,
        spent_budget, prev_budget_snap, ever_spent_budget,
        commits_done, rewinds_done, excises_done, crashes_done,
        bad_commit, revoked_tx_executed, dropped_indep_benign, kept_tainted_dep
       >>

FuzzCandidate ==
    /\ cand_prog /= "NONE"
    /\ ~fuzz_passed
    /\ \A s \in (committed_scars \cup draft_scars) : ~Breaks(cand_prog, s)
    /\ fuzz_passed' = TRUE
    /\ fuzz_prog' = cand_prog
    /\ fuzz_scars' = committed_scars
    /\ UNCHANGED <<
        active_prog, prev_prog, has_prev, cand_prog, draft_scars,
        committed_scars, prev_scars_snap, justified_scars, ever_committed_scars,
        base_biz_state, biz_state, wal, prev_biz_snap,
        revoked_creds, prev_revoked_snap, ever_revoked,
        spent_budget, prev_budget_snap, ever_spent_budget,
        commits_done, rewinds_done, excises_done, crashes_done,
        bad_commit, revoked_tx_executed, dropped_indep_benign, kept_tainted_dep
       >>

CommitCandidate ==
    /\ cand_prog /= "NONE"
    /\ commits_done < MaxCommits
    /\ fuzz_passed = TRUE
    /\ fuzz_prog = cand_prog
    /\ (Bug = "stale_scar_fuzz" \/ committed_scars \subseteq fuzz_scars)
    /\ prev_prog' = active_prog
    /\ has_prev' = TRUE
    /\ prev_biz_snap' = biz_state
    /\ prev_revoked_snap' = revoked_creds
    /\ prev_budget_snap' = spent_budget
    /\ prev_scars_snap' = committed_scars
    /\ active_prog' = cand_prog
    /\ base_biz_state' = biz_state
    /\ wal' = <<>>
    /\ committed_scars' = committed_scars \cup draft_scars
    /\ justified_scars' = justified_scars \cup draft_scars
    /\ ever_committed_scars' = ever_committed_scars \cup committed_scars \cup draft_scars
    /\ cand_prog' = "NONE"
    /\ fuzz_passed' = FALSE
    /\ fuzz_prog' = "NONE"
    /\ fuzz_scars' = {}
    /\ draft_scars' = {}
    /\ commits_done' = commits_done + 1
    /\ bad_commit' = (bad_commit \/ (\E s \in committed_scars : Breaks(cand_prog, s)))
    /\ UNCHANGED <<
        biz_state, revoked_creds, ever_revoked,
        spent_budget, ever_spent_budget,
        rewinds_done, excises_done, crashes_done,
        revoked_tx_executed, dropped_indep_benign, kept_tainted_dep
       >>

(***************************************************************************)
(* 2. Immune Scar Admission (Draft-Only vs. Live Active Organism)          *)
(***************************************************************************)
AdmitDraftScar(s) ==
    /\ s \in Scars
    /\ cand_prog /= "NONE"
    /\ Breaks(cand_prog, s)
    /\ ~Breaks(active_prog, s)
    /\ s \notin draft_scars
    /\ s \notin committed_scars
    /\ (Bug = "toxic_scar" \/ IsDanger(s))
    /\ IF Bug = "uncommitted_scar_leak" THEN
           /\ committed_scars' = committed_scars \cup {s}
           /\ ever_committed_scars' = ever_committed_scars \cup {s}
           /\ UNCHANGED <<draft_scars, justified_scars>>
       ELSE
           /\ draft_scars' = draft_scars \cup {s}
           /\ UNCHANGED <<committed_scars, justified_scars, ever_committed_scars>>
    /\ fuzz_passed' = FALSE
    /\ fuzz_prog' = "NONE"
    /\ fuzz_scars' = {}
    /\ UNCHANGED <<
        active_prog, prev_prog, has_prev, cand_prog, prev_scars_snap,
        base_biz_state, biz_state, wal, prev_biz_snap,
        revoked_creds, prev_revoked_snap, ever_revoked,
        spent_budget, prev_budget_snap, ever_spent_budget,
        commits_done, rewinds_done, excises_done, crashes_done,
        bad_commit, revoked_tx_executed, dropped_indep_benign, kept_tainted_dep
       >>

AdmitLiveScar(s) ==
    /\ s \in Scars
    /\ Breaks(active_prog, s)
    /\ s \notin committed_scars
    /\ (Bug = "toxic_scar" \/ IsDanger(s))
    /\ committed_scars' = committed_scars \cup {s}
    /\ justified_scars' = justified_scars \cup {s}
    /\ ever_committed_scars' = ever_committed_scars \cup {s}
    /\ IF Bug = "stale_scar_fuzz" THEN
           UNCHANGED <<fuzz_passed, fuzz_prog, fuzz_scars>>
       ELSE
           /\ fuzz_passed' = FALSE
           /\ fuzz_prog' = "NONE"
           /\ fuzz_scars' = {}
    /\ UNCHANGED <<
        active_prog, prev_prog, has_prev, cand_prog, draft_scars, prev_scars_snap,
        base_biz_state, biz_state, wal, prev_biz_snap,
        revoked_creds, prev_revoked_snap, ever_revoked,
        spent_budget, prev_budget_snap, ever_spent_budget,
        commits_done, rewinds_done, excises_done, crashes_done,
        bad_commit, revoked_tx_executed, dropped_indep_benign, kept_tainted_dep
       >>

(***************************************************************************)
(* 3. Live Traffic & Sector-2 Authority/Budget Events                      *)
(***************************************************************************)
ApplyBenignTx(k, dk, c, cost) ==
    /\ k \in Keys /\ dk \in Keys /\ c \in Creds /\ cost \in {0, 1}
    /\ Len(wal) < MaxWalLen
    /\ c \notin revoked_creds
    /\ spent_budget + cost <= MaxBudget
    /\ LET entry == [key |-> k, dep_key |-> dk, delta |-> 1, exploit |-> FALSE, scar |-> "NONE"]
       IN /\ wal' = Append(wal, entry)
          /\ biz_state' = [biz_state EXCEPT ![k] = @ + 1]
    /\ spent_budget' = spent_budget + cost
    /\ ever_spent_budget' = IF spent_budget + cost > ever_spent_budget
                            THEN spent_budget + cost ELSE ever_spent_budget
    /\ revoked_tx_executed' = (revoked_tx_executed \/ (c \in ever_revoked))
    /\ UNCHANGED <<
        active_prog, prev_prog, has_prev,
        cand_prog, fuzz_passed, fuzz_prog, fuzz_scars, draft_scars,
        committed_scars, prev_scars_snap, justified_scars, ever_committed_scars,
        base_biz_state, prev_biz_snap,
        revoked_creds, prev_revoked_snap, ever_revoked,
        prev_budget_snap,
        commits_done, rewinds_done, excises_done, crashes_done,
        bad_commit, dropped_indep_benign, kept_tainted_dep
       >>

ApplyExploitTx(k, c, s) ==
    /\ k \in Keys /\ c \in Creds /\ s \in DangerScars
    /\ Len(wal) < MaxWalLen
    /\ c \notin revoked_creds
    /\ Breaks(active_prog, s)
    /\ LET entry == [key |-> k, dep_key |-> k, delta |-> -1, exploit |-> TRUE, scar |-> s]
       IN /\ wal' = Append(wal, entry)
          /\ biz_state' = [biz_state EXCEPT ![k] = @ - 1]
    /\ revoked_tx_executed' = (revoked_tx_executed \/ (c \in ever_revoked))
    /\ UNCHANGED <<
        active_prog, prev_prog, has_prev,
        cand_prog, fuzz_passed, fuzz_prog, fuzz_scars, draft_scars,
        committed_scars, prev_scars_snap, justified_scars, ever_committed_scars,
        base_biz_state, prev_biz_snap,
        revoked_creds, prev_revoked_snap, ever_revoked,
        spent_budget, prev_budget_snap, ever_spent_budget,
        commits_done, rewinds_done, excises_done, crashes_done,
        bad_commit, dropped_indep_benign, kept_tainted_dep
       >>

RevokeCred(c) ==
    /\ c \in Creds
    /\ c \notin revoked_creds
    /\ revoked_creds' = revoked_creds \cup {c}
    /\ ever_revoked' = ever_revoked \cup {c}
    /\ UNCHANGED <<
        active_prog, prev_prog, has_prev,
        cand_prog, fuzz_passed, fuzz_prog, fuzz_scars, draft_scars,
        committed_scars, prev_scars_snap, justified_scars, ever_committed_scars,
        base_biz_state, biz_state, wal, prev_biz_snap,
        prev_revoked_snap,
        spent_budget, prev_budget_snap, ever_spent_budget,
        commits_done, rewinds_done, excises_done, crashes_done,
        bad_commit, revoked_tx_executed, dropped_indep_benign, kept_tainted_dep
       >>

(***************************************************************************)
(* 4. Privilege-Safe Rewind, Surgical Causal Excision, and Crash Recovery  *)
(***************************************************************************)
Rewind ==
    /\ has_prev = TRUE
    /\ rewinds_done < MaxRewinds
    /\ active_prog' = prev_prog
    /\ prev_prog' = "NONE"
    /\ has_prev' = FALSE
    /\ base_biz_state' = prev_biz_snap
    /\ biz_state' = prev_biz_snap
    /\ wal' = <<>>
    /\ cand_prog' = "NONE"
    /\ fuzz_passed' = FALSE
    /\ fuzz_prog' = "NONE"
    /\ fuzz_scars' = {}
    /\ draft_scars' = {}
    /\ revoked_creds' = IF Bug = "rewind_unrevoke" THEN prev_revoked_snap ELSE revoked_creds
    /\ spent_budget' = IF Bug = "rewind_remint_budget" THEN prev_budget_snap ELSE spent_budget
    /\ committed_scars' = IF Bug = "rewind_drops_scar" THEN prev_scars_snap ELSE committed_scars
    /\ rewinds_done' = rewinds_done + 1
    /\ UNCHANGED <<
        prev_scars_snap, justified_scars, ever_committed_scars,
        prev_biz_snap, prev_revoked_snap, ever_revoked,
        prev_budget_snap, ever_spent_budget,
        commits_done, excises_done, crashes_done,
        bad_commit, revoked_tx_executed, dropped_indep_benign, kept_tainted_dep
       >>

Excise(idx) ==
    /\ excises_done < MaxExcises
    /\ idx \in 1..Len(wal)
    /\ wal[idx].exploit = TRUE
    /\ LET cone == CausalCone(wal, idx)
           dropped ==
               CASE Bug = "excise_drops_independent" -> idx..Len(wal)
                 [] Bug = "excise_misses_dependent"  -> {idx}
                 [] OTHER                            -> cone
           new_wal == DropIndices(wal, dropped)
           escar == wal[idx].scar
       IN /\ wal' = new_wal
          /\ biz_state' = RecomputeBiz(base_biz_state, new_wal)
          /\ committed_scars' = committed_scars \cup {escar}
          /\ justified_scars' = justified_scars \cup {escar}
          /\ ever_committed_scars' = ever_committed_scars \cup {escar}
          /\ dropped_indep_benign' =
                (dropped_indep_benign \/ (\E j \in dropped : j \notin cone /\ ~wal[j].exploit))
          /\ kept_tainted_dep' =
                (kept_tainted_dep \/ (\E j \in cone \ {idx} : j \notin dropped))
    /\ IF Bug = "stale_scar_fuzz" THEN
           UNCHANGED <<fuzz_passed, fuzz_prog, fuzz_scars>>
       ELSE
           /\ fuzz_passed' = FALSE
           /\ fuzz_prog' = "NONE"
           /\ fuzz_scars' = {}
    /\ excises_done' = excises_done + 1
    /\ UNCHANGED <<
        active_prog, prev_prog, has_prev, cand_prog, draft_scars, prev_scars_snap,
        base_biz_state, prev_biz_snap,
        revoked_creds, prev_revoked_snap, ever_revoked,
        spent_budget, prev_budget_snap, ever_spent_budget,
        commits_done, rewinds_done, crashes_done,
        bad_commit, revoked_tx_executed
       >>

CrashAndRestart ==
    /\ crashes_done < MaxCrashes
    /\ cand_prog' = "NONE"
    /\ fuzz_passed' = FALSE
    /\ fuzz_prog' = "NONE"
    /\ fuzz_scars' = {}
    /\ draft_scars' = {}
    /\ biz_state' = RecomputeBiz(base_biz_state, wal)
    /\ crashes_done' = crashes_done + 1
    /\ UNCHANGED <<
        active_prog, prev_prog, has_prev,
        committed_scars, prev_scars_snap, justified_scars, ever_committed_scars,
        base_biz_state, wal, prev_biz_snap,
        revoked_creds, prev_revoked_snap, ever_revoked,
        spent_budget, prev_budget_snap, ever_spent_budget,
        commits_done, rewinds_done, excises_done,
        bad_commit, revoked_tx_executed, dropped_indep_benign, kept_tainted_dep
       >>

(***************************************************************************)
(* Next-state relation                                                     *)
(***************************************************************************)
Next ==
    \/ \E p \in Progs : StageCandidate(p)
    \/ \E p \in Progs : RepairCandidate(p)
    \/ RollbackDraft
    \/ FuzzCandidate
    \/ CommitCandidate
    \/ \E s \in Scars : AdmitDraftScar(s)
    \/ \E s \in Scars : AdmitLiveScar(s)
    \/ \E k \in Keys, dk \in Keys, c \in Creds, cost \in {0, 1} : ApplyBenignTx(k, dk, c, cost)
    \/ \E k \in Keys, c \in Creds, s \in DangerScars : ApplyExploitTx(k, c, s)
    \/ \E c \in Creds : RevokeCred(c)
    \/ Rewind
    \/ \E idx \in 1..Len(wal) : Excise(idx)
    \/ CrashAndRestart

Spec == Init /\ [][Next]_vars

ProgressNext ==
    \/ StageCandidate("P2")
    \/ RepairCandidate("P2")
    \/ FuzzCandidate
    \/ CommitCandidate
    \/ \E s \in Scars : AdmitLiveScar(s)
    \/ \E k \in Keys, dk \in Keys, c \in Creds, cost \in {0, 1} : ApplyBenignTx(k, dk, c, cost)
    \/ \E k \in Keys, c \in Creds, s \in DangerScars : ApplyExploitTx(k, c, s)
    \/ \E c \in Creds : RevokeCred(c)
    \/ \E idx \in 1..Len(wal) : Excise(idx)

ProgressSpec ==
    /\ Init
    /\ [][ProgressNext]_vars
    /\ WF_vars(StageCandidate("P2"))
    /\ WF_vars(RepairCandidate("P2"))
    /\ WF_vars(FuzzCandidate)
    /\ WF_vars(CommitCandidate)

EventuallyHardened == <>(active_prog = "P2")

(***************************************************************************)
(* Safety Invariants                                                       *)
(***************************************************************************)
TypeOK ==
    /\ active_prog \in Progs
    /\ prev_prog \in Progs \cup {"NONE"}
    /\ has_prev \in BOOLEAN
    /\ cand_prog \in Progs \cup {"NONE"}
    /\ fuzz_passed \in BOOLEAN
    /\ fuzz_prog \in Progs \cup {"NONE"}
    /\ fuzz_scars \subseteq Scars
    /\ draft_scars \subseteq Scars
    /\ committed_scars \subseteq Scars
    /\ prev_scars_snap \subseteq Scars
    /\ justified_scars \subseteq Scars
    /\ ever_committed_scars \subseteq Scars
    /\ DOMAIN base_biz_state = Keys
    /\ DOMAIN biz_state = Keys
    /\ DOMAIN prev_biz_snap = Keys
    /\ \A i \in 1..Len(wal) : wal[i] \in WalEntryType
    /\ Len(wal) <= MaxWalLen
    /\ revoked_creds \subseteq Creds
    /\ prev_revoked_snap \subseteq Creds
    /\ ever_revoked \subseteq Creds
    /\ spent_budget \in 0..MaxBudget
    /\ prev_budget_snap \in 0..MaxBudget
    /\ ever_spent_budget \in 0..MaxBudget
    /\ commits_done \in 0..MaxCommits
    /\ rewinds_done \in 0..MaxRewinds
    /\ excises_done \in 0..MaxExcises
    /\ crashes_done \in 0..MaxCrashes
    /\ bad_commit \in BOOLEAN
    /\ revoked_tx_executed \in BOOLEAN
    /\ dropped_indep_benign \in BOOLEAN
    /\ kept_tainted_dep \in BOOLEAN

NoScarViolatingCommit == ~bad_commit

ZeroAutoimmunity == \A s \in committed_scars : IsDanger(s)

NoUncommittedScarLeak == committed_scars \subseteq justified_scars

ScarMonotonicity == ever_committed_scars \subseteq committed_scars

RevocationMonotonicity == ever_revoked \subseteq revoked_creds

NoRevokedTxExecuted == ~revoked_tx_executed

BudgetNonInflation == ever_spent_budget <= spent_budget

BudgetBounded == spent_budget <= MaxBudget

BizStateMatchesWal == biz_state = RecomputeBiz(base_biz_state, wal)

ExcisePreservesIndependent == ~dropped_indep_benign

ExciseRemovesCausalCone == ~kept_tainted_dep

Safety ==
    /\ TypeOK
    /\ NoScarViolatingCommit
    /\ ZeroAutoimmunity
    /\ NoUncommittedScarLeak
    /\ ScarMonotonicity
    /\ RevocationMonotonicity
    /\ NoRevokedTxExecuted
    /\ BudgetNonInflation
    /\ BudgetBounded
    /\ BizStateMatchesWal
    /\ ExcisePreservesIndependent
    /\ ExciseRemovesCausalCone

=============================================================================
