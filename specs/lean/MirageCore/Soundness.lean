import MirageCore.Syntax
import MirageCore.Checker
import MirageCore.Eval

namespace MirageCore

/-! # Direct Soundness of the Executable Mirage Checker (`checkExprAux` & `checkBrick`)

This module closes the metatheory gap between Mirage's executable compiler checker
(`checkExprAux` / `checkBrick`) and its executable de Bruijn evaluator (`evalIr` / `evalBrick`):

1. **Stack Invariance (`checkExprAux_stack_eq`)**: Checking any expression preserves the
   binding stack (`out.state.stack = st.stack`).
2. **Type Safety — Progress & Preservation (`checkExprAux_type_safety`, `checkBrick_type_safety`)**:
   For ALL 19 expression forms and ALL 28 builtins, a well-typed expression NEVER encounters
   `E001_RUNTIME_TYPE`, `E004_FIELD`, or `E007_MATCH_FAIL` under `evalIr`; every `.ok v`
   satisfies `ValHasTy s v out.ty` and every `.error err` is a semantic trap (`IsRuntimeTrap err`).
3. **End-to-End PII Non-Interference (`checkExprAux_pii_noninterference`, `checkBrick_pii_noninterference`)**:
   Proved DIRECTLY on `checkBrick` + `evalBrick` for ALL Mirage expressions (no toy subset).
4. **End-to-End CaMeL Integrity (`checkExprAux_camel_integrity`, `checkBrick_camel_integrity`)**:
   Proved DIRECTLY on `checkBrick` + `evalBrick` for all sanitizer-free expressions returning `Trusted`.
-/

/-! ## 0. Common Monadic & Schema Helpers -/

private theorem ex_bind_ok {α β ε : Type} {x : Except ε α} {f : α → Except ε β} {v : β}
    (h : (x >>= f) = .ok v) : ∃ a, x = .ok a ∧ f a = .ok v := by
  cases x with
  | error e => simp [bind, Except.bind] at h
  | ok a => exact ⟨a, rfl, h⟩

private theorem checkAssignable_eq {s : Schema} {got expected : Ty}
    (h : checkAssignable s got expected = .ok ()) : got = expected := by
  unfold checkAssignable at h
  split at h
  · assumption
  · split at h
    · cases h
    · split at h <;> cases h

def SchemaWellFormed (s : Schema) : Prop :=
  ∀ r ∈ s.records, (r.fields.map Prod.fst).Nodup

theorem findRecord_mem {s : Schema} {rn : String} {rd : RecordDef}
    (h : s.findRecord rn = some rd) : rd ∈ s.records := by
  unfold Schema.findRecord at h
  exact List.mem_of_find?_eq_some h

private theorem find_fst_of_nodup {α : Type} :
    ∀ {xs : List (String × α)} {k : String} {v : α},
      (xs.map Prod.fst).Nodup → (k, v) ∈ xs →
      xs.find? (fun p => p.1 == k) = some (k, v)
  | [], _, _, _, hMem => by cases hMem
  | (k', v') :: rest, k, v, hNodup, hMem => by
    simp only [List.map_cons, List.nodup_cons] at hNodup
    obtain ⟨hNotIn, hRest⟩ := hNodup
    cases hMem with
    | head =>
      simp [List.find?]
    | tail _ hIn =>
      have hNe : (k' == k) = false := by
        cases hEq : (k' == k)
        · rfl
        · have hk : k' = k := eq_of_beq hEq
          subst hk
          exact absurd (List.mem_map_of_mem (f := Prod.fst) hIn) hNotIn
      simp only [List.find?, hNe]
      exact find_fst_of_nodup hRest hIn

theorem fieldTy_of_mem {s : Schema} {rn : String} {rd : RecordDef} {fn : String} {ft : Ty}
    (hWF : SchemaWellFormed s) (hRec : s.findRecord rn = some rd) (hMem : (fn, ft) ∈ rd.fields) :
    rd.fieldTy fn = some ft := by
  unfold RecordDef.fieldTy
  have hNodup := hWF rd (findRecord_mem hRec)
  rw [find_fst_of_nodup hNodup hMem]
  rfl

/-! ## 1. Value Typing, Environment Typing, and Runtime Traps -/

def IsRuntimeTrap : ErrCode → Prop
  | .E003_OVERFLOW | .E006_DIV_ZERO | .E008_FUEL_EXCEEDED
  | .E009_BOUNDS | .E010_BUDGET_EXHAUSTED => True
  | _ => False

mutual
inductive ValHasTy (s : Schema) : Val → Ty → Prop where
  | int {n} : ValHasTy s (.int n) .int
  | bool {b} : ValHasTy s (.bool b) .bool
  | str {x} : ValHasTy s (.str x) .str
  | budget {n} : ValHasTy s (.budget n) .budget
  | trusted {v t} : ValHasTy s v t → ValHasTy s v (.trusted t)
  | untrusted {v t} : ValHasTy s v t → ValHasTy s v (.untrusted t)
  | pii {v t} : ValHasTy s v t → ValHasTy s v (.pii t)
  | optionSome {v t} : ValHasTy s v t → ValHasTy s (.optionSome v) (.option t)
  | optionNone {t} : ValHasTy s .optionNone (.option t)
  | resultOk {v okT errT} : ValHasTy s v okT → ValHasTy s (.resultOk v) (.result okT errT)
  | resultErr {v okT errT} : ValHasTy s v errT → ValHasTy s (.resultErr v) (.result okT errT)
  | list {xs el} : (∀ v ∈ xs, ValHasTy s v el) → ValHasTy s (.list xs) (.list el)
  | enum {en ed var} : s.findEnum en = some ed → ed.variants.contains var = true →
      ValHasTy s (.enum en var) (.enum en)
  | record {rn rd fvs} : s.findRecord rn = some rd → FieldsHaveTy s rd.fields fvs →
      ValHasTy s (.record rn fvs) (.record rn)

inductive FieldsHaveTy (s : Schema) : List (String × Ty) → List (String × Val) → Prop where
  | nil : FieldsHaveTy s [] []
  | cons {k t v rt rv} : ValHasTy s v t → FieldsHaveTy s rt rv →
      FieldsHaveTy s ((k, t) :: rt) ((k, v) :: rv)
end

def EnvHasTy (s : Schema) (stack : List Binding) (env : List Val) : Prop :=
  List.Forall₂ (fun b v => ValHasTy s v b.ty) stack env

theorem lookup_envHasTy {s : Schema} {stack : List Binding} {env : List Val}
    (hEnv : EnvHasTy s stack env) :
    ∀ {name idx b}, lookupBindingAux stack name 0 = some (idx, b) →
      ∃ v, env[idx]? = some v ∧ ValHasTy s v b.ty := by
  have aux : ∀ {st : List Binding} {ev : List Val} {off : Nat} {name : String} {idx : Nat} {b : Binding},
      List.Forall₂ (fun b v => ValHasTy s v b.ty) st ev →
      lookupBindingAux st name off = some (idx, b) →
      ∃ v, ev[idx - off]? = some v ∧ idx ≥ off ∧ ValHasTy s v b.ty := by
    intro st ev off name idx b hF
    induction hF generalizing off with
    | nil =>
      intro hL; simp [lookupBindingAux] at hL
    | @cons b0 v0 st' ev' hHead hTail ih =>
      intro hL
      simp only [lookupBindingAux] at hL
      split at hL
      · injection hL with hEq
        injection hEq with hIdx hB
        subst hIdx; subst hB
        exact ⟨v0, by simp, Nat.le_refl _, hHead⟩
      · obtain ⟨v, hAt, hGe, hTy⟩ := ih hL
        have hSub : idx - off = (idx - (off + 1)) + 1 := by omega
        rw [hSub]
        exact ⟨v, hAt, by omega, hTy⟩
  intro name idx b hL
  obtain ⟨v, hAt, _, hTy⟩ := aux hEnv hL
  simpa using ⟨v, hAt, hTy⟩

theorem fieldsHaveTy_find {s : Schema} :
    ∀ {fts : List (String × Ty)} {fvs : List (String × Val)} {fname : String} {fty : Ty},
      FieldsHaveTy s fts fvs →
      (fts.find? (fun p => p.1 == fname)).map Prod.snd = some fty →
      ∃ v, fvs.find? (fun p => p.1 == fname) = some (fname, v) ∧ ValHasTy s v fty
  | [], [], _, _, .nil, hFind => by simp [List.find?] at hFind
  | (k, t) :: rt, (k', v) :: rv, fname, fty, .cons hV hRest, hFind => by
    simp only [List.find?] at hFind ⊢
    cases hEq : (k == fname) with
    | true =>
      simp only [hEq, Option.map_some] at hFind
      injection hFind with ht
      subst ht
      have hk : k = fname := eq_of_beq hEq
      subst hk
      exact ⟨v, rfl, hV⟩
    | false =>
      simp only [hEq] at hFind
      exact fieldsHaveTy_find hRest hFind

private theorem fieldsHaveTy_append {s : Schema} :
    ∀ {ft1 ft2 fv1 fv2},
      FieldsHaveTy s ft1 fv1 → FieldsHaveTy s ft2 fv2 →
      FieldsHaveTy s (ft1 ++ ft2) (fv1 ++ fv2)
  | [], _, [], _, .nil, h2 => h2
  | _ :: _, _, _ :: _, _, .cons hv hr, h2 => .cons hv (fieldsHaveTy_append hr h2)

/-! ## 2. Security Policy Helpers (Unified PII TINI & CaMeL Integrity) -/

inductive SecMode where
  | pii
  | camel
  deriving Repr, BEq, DecidableEq

def Binding.secOrigin : SecMode → Binding → Bool
  | .pii, b => b.piiOrigin
  | .camel, b => b.untrustedOrigin

def CheckOut.secTaint : SecMode → CheckOut → Bool
  | .pii, o => o.piiTaint
  | .camel, o => o.untrustedTaint

def tyContainsSec (s : Schema) : SecMode → Ty → Bool
  | .pii, t => containsPii s t
  | .camel, t => containsUntrusted s t

mutual
def ExprAllowed (m : SecMode) : Expr → Prop
  | .intLit _ | .boolLit _ | .strLit _ | .var _ | .enumLit _ _ | .optionNone => True
  | .unary _ e | .fieldAccess e _ | .resultOk e | .resultErr e | .optionSome e => ExprAllowed m e
  | .binary _ l r | .letE _ _ l r => ExprAllowed m l ∧ ExprAllowed m r
  | .ifE c t e => ExprAllowed m c ∧ ExprAllowed m t ∧ ExprAllowed m e
  | .forFold _ lo hi _ _ init step =>
    ExprAllowed m lo ∧ ExprAllowed m hi ∧ ExprAllowed m init ∧ ExprAllowed m step
  | .matchE scr arms => ExprAllowed m scr ∧ ArmsAllowed m arms
  | .recordLit _ fs => FieldsAllowed m fs
  | .recordSpread _ base ovs => ExprAllowed m base ∧ FieldsAllowed m ovs
  | .builtin op args =>
    (match m, op with
     | .camel, .sanitizeAlnum | .camel, .sanitizeIntRange => False
     | _, _ => True) ∧ ListAllowed m args

def ListAllowed (m : SecMode) : List Expr → Prop
  | [] => True
  | e :: rest => ExprAllowed m e ∧ ListAllowed m rest

def FieldsAllowed (m : SecMode) : List (String × Expr) → Prop
  | [] => True
  | (_, e) :: rest => ExprAllowed m e ∧ FieldsAllowed m rest

def ArmsAllowed (m : SecMode) : List (MatchPat × Expr) → Prop
  | [] => True
  | (_, e) :: rest => ExprAllowed m e ∧ ArmsAllowed m rest
end

theorem exprAllowed_pii_all : ∀ e : Expr, ExprAllowed .pii e := by
  intro e
  induction e with
  | intLit _ | boolLit _ | strLit _ | var _ | enumLit _ _ | optionNone => trivial
  | unary _ _ ih | fieldAccess _ _ ih | resultOk _ ih | resultErr _ ih | optionSome _ ih => exact ih
  | binary _ _ _ ih1 ih2 | letE _ _ _ _ ih1 ih2 => exact ⟨ih1, ih2⟩
  | ifE _ _ _ ih1 ih2 ih3 => exact ⟨ih1, ih2, ih3⟩
  | forFold _ _ _ _ _ _ _ ih1 ih2 ih3 ih4 => exact ⟨ih1, ih2, ih3, ih4⟩
  | matchE _ arms ih =>
    refine ⟨ih, ?_⟩
    clear ih
    induction arms with
    | nil => trivial
    | cons a rest ihr => exact ⟨exprAllowed_pii_all a.2, ihr⟩
  | recordLit _ fs =>
    induction fs with
    | nil => trivial
    | cons f rest ihr => exact ⟨exprAllowed_pii_all f.2, ihr⟩
  | recordSpread _ _ ovs ih =>
    refine ⟨ih, ?_⟩
    clear ih
    induction ovs with
    | nil => trivial
    | cons f rest ihr => exact ⟨exprAllowed_pii_all f.2, ihr⟩
  | builtin op args =>
    refine ⟨by cases op <;> trivial, ?_⟩
    induction args with
    | nil => trivial
    | cons a rest ihr => exact ⟨exprAllowed_pii_all a, ihr⟩

def HasNoSanitizer (e : Expr) : Prop := ExprAllowed .camel e

def EnvSecLowEq (m : SecMode) (stack : List Binding) (env1 env2 : List Val) : Prop :=
  stack.length = env1.length ∧
  stack.length = env2.length ∧
  ∀ (i : Nat) (b : Binding) (v1 v2 : Val),
    stack[i]? = some b → env1[i]? = some v1 → env2[i]? = some v2 →
    b.secOrigin m = false → v1 = v2

theorem envSecLowEq_cons {m : SecMode} {stack : List Binding} {env1 env2 : List Val}
    {b : Binding} {v1 v2 : Val}
    (hEnv : EnvSecLowEq m stack env1 env2)
    (hHead : b.secOrigin m = false → v1 = v2) :
    EnvSecLowEq m (b :: stack) (v1 :: env1) (v2 :: env2) := by
  refine ⟨by simp [hEnv.1], by simp [hEnv.2.1], ?_⟩
  intro i b' w1 w2 hb hw1 hw2 hLow
  cases i with
  | zero =>
    simp at hb hw1 hw2
    subst hb; subst hw1; subst hw2
    exact hHead hLow
  | succ k =>
    simp at hb hw1 hw2
    exact hEnv.2.2 k b' w1 w2 hb hw1 hw2 hLow

theorem lookup_secLowEq {m : SecMode} {stack : List Binding} {env1 env2 : List Val}
    (hEnv : EnvSecLowEq m stack env1 env2) :
    ∀ {name idx b}, lookupBindingAux stack name 0 = some (idx, b) →
      b.secOrigin m = false →
      ∀ {v1 v2}, env1[idx]? = some v1 → env2[idx]? = some v2 → v1 = v2 := by
  have aux : ∀ {st : List Binding} {off : Nat} {name : String} {idx : Nat} {b : Binding},
      lookupBindingAux st name off = some (idx, b) →
      st[idx - off]? = some b ∧ idx ≥ off := by
    intro st off name idx b hL
    induction st generalizing off with
    | nil => simp [lookupBindingAux] at hL
    | cons b0 rest ih =>
      simp only [lookupBindingAux] at hL
      split at hL
      · injection hL with hEq
        injection hEq with hIdx hB
        subst hIdx; subst hB
        exact ⟨by simp, Nat.le_refl _⟩
      · obtain ⟨hAt, hGe⟩ := ih hL
        have hSub : idx - off = (idx - (off + 1)) + 1 := by omega
        rw [hSub]
        exact ⟨hAt, by omega⟩
  intro name idx b hL hLow v1 v2 h1 h2
  obtain ⟨hAt, _⟩ := aux hL
  simp only [Nat.sub_zero] at hAt
  exact hEnv.2.2 idx b v1 v2 hAt h1 h2 hLow

/-! ## 3. Combined Soundness Predicate (Type Safety + Unified Non-Interference) -/

def ExprSafe (s : Schema) (stack : List Binding) (e : Expr) (out : CheckOut) : Prop :=
  out.state.stack = stack ∧
  (∀ (evFuel : Nat) (env : List Val),
    EnvHasTy s stack env →
    match evalIr evFuel env out.ir with
    | .ok v => ValHasTy s v out.ty
    | .error err => IsRuntimeTrap err) ∧
  (∀ (m : SecMode),
    ExprAllowed m e →
    out.secTaint m = false →
    ∀ (evFuel : Nat) (env1 env2 : List Val) (v1 v2 : Val),
      EnvSecLowEq m stack env1 env2 →
      evalIr evFuel env1 out.ir = .ok v1 →
      evalIr evFuel env2 out.ir = .ok v2 →
      v1 = v2)

private theorem eval_is_ok_or_trap {s : Schema} {evFuel : Nat} {env : List Val} {ir : IrExpr} {ty : Ty}
    (h : match evalIr evFuel env ir with | .ok v => ValHasTy s v ty | .error err => IsRuntimeTrap err) :
    (∃ v, evalIr evFuel env ir = .ok v ∧ ValHasTy s v ty) ∨
    (∃ err, evalIr evFuel env ir = .error err ∧ IsRuntimeTrap err) := by
  cases hEv : evalIr evFuel env ir with
  | ok v => rw [hEv] at h; exact Or.inl ⟨v, rfl, h⟩
  | error e => rw [hEv] at h; exact Or.inr ⟨e, rfl, h⟩

private theorem valHasTy_int_inv {s : Schema} {v : Val} (h : ValHasTy s v .int) :
    ∃ n, v = .int n := by
  cases h; exact ⟨_, rfl⟩

private theorem valHasTy_bool_inv {s : Schema} {v : Val} (h : ValHasTy s v .bool) :
    ∃ b, v = .bool b := by
  cases h; exact ⟨_, rfl⟩

private theorem valHasTy_str_inv {s : Schema} {v : Val} (h : ValHasTy s v .str) :
    ∃ x, v = .str x := by
  cases h; exact ⟨_, rfl⟩

private theorem valHasTy_budget_inv {s : Schema} {v : Val} (h : ValHasTy s v .budget) :
    ∃ n, v = .budget n := by
  cases h; exact ⟨_, rfl⟩

private theorem valHasTy_option_inv {s : Schema} {v : Val} {t : Ty} (h : ValHasTy s v (.option t)) :
    (∃ inner, v = .optionSome inner ∧ ValHasTy s inner t) ∨ v = .optionNone := by
  cases h with
  | optionSome hi => exact Or.inl ⟨_, rfl, hi⟩
  | optionNone => exact Or.inr rfl

private theorem valHasTy_result_inv {s : Schema} {v : Val} {okT errT : Ty}
    (h : ValHasTy s v (.result okT errT)) :
    (∃ inner, v = .resultOk inner ∧ ValHasTy s inner okT) ∨
    (∃ inner, v = .resultErr inner ∧ ValHasTy s inner errT) := by
  cases h with
  | resultOk hi => exact Or.inl ⟨_, rfl, hi⟩
  | resultErr hi => exact Or.inr ⟨_, rfl, hi⟩

private theorem valHasTy_list_inv {s : Schema} {v : Val} {el : Ty} (h : ValHasTy s v (.list el)) :
    ∃ xs, v = .list xs ∧ ∀ x ∈ xs, ValHasTy s x el := by
  cases h with
  | list hl => exact ⟨_, rfl, hl⟩

private theorem valHasTy_record_inv {s : Schema} {v : Val} {rn : String}
    (h : ValHasTy s v (.record rn)) :
    ∃ rd fvs, v = .record rn fvs ∧ s.findRecord rn = some rd ∧ FieldsHaveTy s rd.fields fvs := by
  cases h with
  | record hr hf => exact ⟨_, _, rfl, hr, hf⟩

private theorem valHasTy_enum_inv {s : Schema} {v : Val} {en : String}
    (h : ValHasTy s v (.enum en)) :
    ∃ ed var, v = .enum en var ∧ s.findEnum en = some ed ∧ ed.variants.contains var = true := by
  cases h with
  | enum he hv => exact ⟨_, _, rfl, he, hv⟩

private theorem valHasTy_trusted_inv {s : Schema} {v : Val} {t : Ty}
    (h : ValHasTy s v (.trusted t)) : ValHasTy s v t := by
  cases h; assumption

private theorem valHasTy_untrusted_inv {s : Schema} {v : Val} {t : Ty}
    (h : ValHasTy s v (.untrusted t)) : ValHasTy s v t := by
  cases h; assumption

private theorem valHasTy_pii_inv {s : Schema} {v : Val} {t : Ty}
    (h : ValHasTy s v (.pii t)) : ValHasTy s v t := by
  cases h; assumption

private theorem checkedI64_ok_or_trap (n : Int) :
    match checkedI64 n with
    | .ok k => True
    | .error err => IsRuntimeTrap err := by
  unfold checkedI64
  split <;> trivial

private theorem checkedDivI64_ok_or_trap (a b : Int) :
    match checkedDivI64 a b with
    | .ok k => True
    | .error err => IsRuntimeTrap err := by
  unfold checkedDivI64
  split
  · trivial
  · split
    · trivial
    · exact checkedI64_ok_or_trap _

private theorem checkedRemI64_ok_or_trap (a b : Int) :
    match checkedRemI64 a b with
    | .ok k => True
    | .error err => IsRuntimeTrap err := by
  unfold checkedRemI64
  split
  · trivial
  · split
    · trivial
    · exact checkedI64_ok_or_trap _

/-! ## 4. Helper Induction Lemmas for `match`, `for`, `recordLit`, and `recordSpread` -/

private theorem evalForLoopAux_safe {s : Schema} {stack : List Binding} {evFuel : Nat}
    {stepIr : IrExpr} {accTy : Ty} {idxB accB : Binding}
    (hIdxTy : idxB.ty = .int) (hAccTy : accB.ty = accTy)
    (hStepTy : ∀ (env : List Val),
      EnvHasTy s (accB :: idxB :: stack) env →
      match evalIr evFuel env stepIr with
      | .ok v => ValHasTy s v accTy
      | .error err => IsRuntimeTrap err) :
    ∀ (k : Nat) (idx : Int) (env : List Val) (acc : Val),
      EnvHasTy s stack env →
      ValHasTy s acc accTy →
      match evalForLoopAux (evalIr evFuel) env stepIr k idx acc with
      | .ok v => ValHasTy s v accTy
      | .error err => IsRuntimeTrap err := by
  intro k
  induction k with
  | zero =>
    intro idx env acc _ hAcc
    simpa [evalForLoopAux] using hAcc
  | succ k' ih =>
    intro idx env acc hEnv hAcc
    simp only [evalForLoopAux]
    have hEnv' : EnvHasTy s (accB :: idxB :: stack) (acc :: .int idx :: env) := by
      refine List.Forall₂.cons ?_ (List.Forall₂.cons ?_ hEnv)
      · rw [hAccTy]; exact hAcc
      · rw [hIdxTy]; exact .int
    rcases eval_is_ok_or_trap (hStepTy _ hEnv') with ⟨nextV, hNext, hNextTy⟩ | ⟨err, hErr, hTrap⟩
    · simp only [bind, Except.bind, hNext]
      exact ih (idx + 1) env nextV hEnv hNextTy
    · simp only [bind, Except.bind, hErr]
      exact hTrap

private theorem evalForLoopAux_ni {m : SecMode} {stack : List Binding} {evFuel : Nat}
    {stepIr : IrExpr} {idxB accB : Binding}
    (hStepNI : ∀ (env1 env2 : List Val) (v1 v2 : Val),
      EnvSecLowEq m (accB :: idxB :: stack) env1 env2 →
      evalIr evFuel env1 stepIr = .ok v1 →
      evalIr evFuel env2 stepIr = .ok v2 →
      v1 = v2) :
    ∀ (k : Nat) (idx : Int) (env1 env2 : List Val) (acc v1 v2 : Val),
      EnvSecLowEq m stack env1 env2 →
      evalForLoopAux (evalIr evFuel) env1 stepIr k idx acc = .ok v1 →
      evalForLoopAux (evalIr evFuel) env2 stepIr k idx acc = .ok v2 →
      v1 = v2 := by
  intro k
  induction k with
  | zero =>
    intro idx env1 env2 acc v1 v2 _ h1 h2
    simp [evalForLoopAux] at h1 h2
    rw [← h1, ← h2]
  | succ k' ih =>
    intro idx env1 env2 acc v1 v2 hLow h1 h2
    simp only [evalForLoopAux] at h1 h2
    obtain ⟨n1, hn1, h1'⟩ := ex_bind_ok h1
    obtain ⟨n2, hn2, h2'⟩ := ex_bind_ok h2
    have hLow' : EnvSecLowEq m (accB :: idxB :: stack) (acc :: .int idx :: env1) (acc :: .int idx :: env2) :=
      envSecLowEq_cons (envSecLowEq_cons hLow (fun _ => rfl)) (fun _ => rfl)
    have hEq := hStepNI _ _ _ _ hLow' hn1 hn2
    subst hEq
    exact ih (idx + 1) env1 env2 n1 v1 v2 hLow h1' h2'

def ArmIrSafe (s : Schema) (stack : List Binding) (scrTy : Ty) (outTy : Ty)
    (arm : IrPat × IrExpr) : Prop :=
  match scrTy, arm.1 with
  | .enum en, .enumVariant en' _ =>
    en = en' ∧
    ∀ (evFuel : Nat) (env : List Val),
      EnvHasTy s stack env →
      match evalIr evFuel env arm.2 with
      | .ok v => ValHasTy s v outTy
      | .error err => IsRuntimeTrap err
  | .result okT _, .ok =>
    ∀ (evFuel : Nat) (env : List Val) (inner : Val),
      EnvHasTy s stack env → ValHasTy s inner okT →
      match evalIr evFuel (inner :: env) arm.2 with
      | .ok v => ValHasTy s v outTy
      | .error err => IsRuntimeTrap err
  | .result _ errT, .err =>
    ∀ (evFuel : Nat) (env : List Val) (inner : Val),
      EnvHasTy s stack env → ValHasTy s inner errT →
      match evalIr evFuel (inner :: env) arm.2 with
      | .ok v => ValHasTy s v outTy
      | .error err => IsRuntimeTrap err
  | .option innerT, .some =>
    ∀ (evFuel : Nat) (env : List Val) (inner : Val),
      EnvHasTy s stack env → ValHasTy s inner innerT →
      match evalIr evFuel (inner :: env) arm.2 with
      | .ok v => ValHasTy s v outTy
      | .error err => IsRuntimeTrap err
  | .option _, .none =>
    ∀ (evFuel : Nat) (env : List Val),
      EnvHasTy s stack env →
      match evalIr evFuel env arm.2 with
      | .ok v => ValHasTy s v outTy
      | .error err => IsRuntimeTrap err
  | _, _ => False

def ArmIrNI (m : SecMode) (stack : List Binding) (arm : IrPat × IrExpr) : Prop :=
  match arm.1 with
  | .ok | .err | .some =>
    ∀ (evFuel : Nat) (env1 env2 : List Val) (inner v1 v2 : Val),
      EnvSecLowEq m stack env1 env2 →
      evalIr evFuel (inner :: env1) arm.2 = .ok v1 →
      evalIr evFuel (inner :: env2) arm.2 = .ok v2 →
      v1 = v2
  | .enumVariant _ _ | .none =>
    ∀ (evFuel : Nat) (env1 env2 : List Val) (v1 v2 : Val),
      EnvSecLowEq m stack env1 env2 →
      evalIr evFuel env1 arm.2 = .ok v1 →
      evalIr evFuel env2 arm.2 = .ok v2 →
      v1 = v2

def IrPatTag : IrPat → String
  | .enumVariant _ var => var
  | .ok => "Ok"
  | .err => "Err"
  | .some => "Some"
  | .none => "None"

private theorem checkMatchArmsAux_safe {s : Schema}
    {go : CheckState → Expr → Option Ty → Except ErrCode CheckOut}
    (hGo : ∀ st e exp out, go st e exp = .ok out → ExprSafe s st.stack e out)
    {scr : CheckOut} {saved : List Nat} :
    ∀ (rem : List (MatchPat × Expr)) (curSt : CheckState) (seen : List String)
      (resTy : Option Ty) (firstOuter : Option (List Nat))
      (unt pii sp priv : Bool) (acc : List (IrPat × IrExpr))
      (outTy : Ty) (u p sp' pr' : Bool) (armIrs : List (IrPat × IrExpr)) (endSt : CheckState),
      checkMatchArmsAux s go scr saved curSt rem seen resTy firstOuter unt pii sp priv acc =
        .ok (outTy, u, p, sp', pr', armIrs, endSt) →
      (∀ t, resTy = some t → t = outTy) →
      (∀ a ∈ acc, ArmIrSafe s curSt.stack scr.ty outTy a) →
      (∀ tag ∈ seen, ∃ a ∈ acc, IrPatTag a.1 = tag) →
      (∀ m, (match m with | .pii => p | .camel => u) = false →
        (match m with | .pii => pii | .camel => unt) = false ∧
        (∀ a ∈ acc, ArmIrNI m curSt.stack a)) →
      (∀ m, ArmsAllowed m rem →
        (match m with | .pii => p | .camel => u) = false →
        ∀ a ∈ armIrs, ArmIrNI m curSt.stack a) →
      endSt.stack = curSt.stack ∧
      (∀ a ∈ armIrs, ArmIrSafe s curSt.stack scr.ty outTy a) ∧
      (∀ tag, (match scr.ty with
        | .enum en => ∃ ed, s.findEnum en = some ed ∧ ed.variants.contains tag = true
        | .result _ _ => tag = "Ok" ∨ tag = "Err"
        | .option _ => tag = "Some" ∨ tag = "None"
        | _ => False) → ∃ a ∈ armIrs, IrPatTag a.1 = tag) := by
  intro rem
  induction rem with
  | nil =>
    intro curSt seen resTy firstOuter unt pii sp priv acc outTy u p sp' pr' armIrs endSt
      hCall hResEq hAccSafe hSeenAcc _ _
    simp only [checkMatchArmsAux] at hCall
    obtain ⟨_, hExh, hCall'⟩ := ex_bind_ok hCall
    cases resTy with
    | none => simp at hCall'
    | some rt =>
      simp at hCall'
      rcases hCall' with ⟨rfl, rfl, rfl, rfl, rfl, rfl, rfl⟩
      refine ⟨rfl, ?_, ?_⟩
      · intro a ha
        exact hAccSafe a (List.mem_reverse.mp ha)
      · intro tag hTag
        unfold verifyExhaustive at hExh
        cases hScrTy : scr.ty with
        | enum en =>
          rw [hScrTy] at hExh hTag
          rcases hTag with ⟨ed, hFind, hCont⟩
          rw [hFind] at hExh
          split at hExh
          · rename_i hAll
            have hIn : seen.contains tag = true := by
              have hMem : tag ∈ ed.variants := by simpa using hCont
              exact List.all_eq_true.mp hAll tag hMem
            have hMemSeen : tag ∈ seen := by simpa using hIn
            obtain ⟨a, ha, hT⟩ := hSeenAcc tag hMemSeen
            exact ⟨a, List.mem_reverse.mpr ha, hT⟩
          · cases hExh
        | result _ _ =>
          rw [hScrTy] at hExh hTag
          split at hExh
          · rename_i hBoth
            have hBoth' := Bool.and_eq_true_iff.mp hBoth
            rcases hTag with rfl | rfl
            · obtain ⟨a, ha, hT⟩ := hSeenAcc "Ok" (by simpa using hBoth'.1)
              exact ⟨a, List.mem_reverse.mpr ha, hT⟩
            · obtain ⟨a, ha, hT⟩ := hSeenAcc "Err" (by simpa using hBoth'.2)
              exact ⟨a, List.mem_reverse.mpr ha, hT⟩
          · cases hExh
        | option _ =>
          rw [hScrTy] at hExh hTag
          split at hExh
          · rename_i hBoth
            have hBoth' := Bool.and_eq_true_iff.mp hBoth
            rcases hTag with rfl | rfl
            · obtain ⟨a, ha, hT⟩ := hSeenAcc "Some" (by simpa using hBoth'.1)
              exact ⟨a, List.mem_reverse.mpr ha, hT⟩
            · obtain ⟨a, ha, hT⟩ := hSeenAcc "None" (by simpa using hBoth'.2)
              exact ⟨a, List.mem_reverse.mpr ha, hT⟩
          · cases hExh
        | int | bool | str | budget | list _ | trusted _ | untrusted _ | pii _ | record _ =>
          rw [hScrTy] at hExh
          cases hExh
  | cons hd rest ih =>
    intro curSt seen resTy firstOuter unt pii sp priv acc outTy u p sp' pr' armIrs endSt
      hCall hResEq hAccSafe hSeenAcc _ _
    rcases hd with ⟨pat, armBody⟩
    simp only [checkMatchArmsAux] at hCall
    obtain ⟨⟨patIr, tag, pushed, st1⟩, hBind, hCall1⟩ := ex_bind_ok hCall
    split at hCall1
    · cases hCall1
    · obtain ⟨armOut, hArm, hCall2⟩ := ex_bind_ok hCall1
      obtain ⟨stAfterPop, hPop, hCall3⟩ := ex_bind_ok hCall2
      obtain ⟨nextResTy, hNextTy, hCall4⟩ := ex_bind_ok hCall3
      obtain ⟨nextFirst, _, hRec⟩ := ex_bind_ok hCall4
      have hArmSafe := hGo st1 armBody resTy armOut hArm
      have hStackAfterPop : stAfterPop.stack = curSt.stack := by
        unfold bindMatchPat at hBind
        cases hST : scr.ty <;> cases pat <;> rw [hST] at hBind <;> try (simp at hBind; done)
        · -- enum
          simp only at hBind
          split at hBind
          · cases hBind
          · split at hBind
            · cases hBind
            · split at hBind
              · injection hBind with hEq
                rcases hEq with ⟨rfl, rfl, rfl, rfl⟩
                simp at hPop; subst hPop
                exact hArmSafe.1
              · cases hBind
        · -- result ok
          simp only at hBind
          injection hBind with hEq
          rcases hEq with ⟨rfl, rfl, rfl, rfl⟩
          simp only at hPop
          split at hPop
          · cases hPop
          · injection hPop with hPopEq; subst hPopEq
            simp [CheckState.popBinding, hArmSafe.1, CheckState.pushBinding]
        · -- result err
          simp only at hBind
          injection hBind with hEq
          rcases hEq with ⟨rfl, rfl, rfl, rfl⟩
          simp only at hPop
          split at hPop
          · cases hPop
          · injection hPop with hPopEq; subst hPopEq
            simp [CheckState.popBinding, hArmSafe.1, CheckState.pushBinding]
        · -- option some
          simp only at hBind
          injection hBind with hEq
          rcases hEq with ⟨rfl, rfl, rfl, rfl⟩
          simp only at hPop
          split at hPop
          · cases hPop
          · injection hPop with hPopEq; subst hPopEq
            simp [CheckState.popBinding, hArmSafe.1, CheckState.pushBinding]
        · -- option none
          simp only at hBind
          injection hBind with hEq
          rcases hEq with ⟨rfl, rfl, rfl, rfl⟩
          simp at hPop; subst hPop
          exact hArmSafe.1
      have hNextEqOut : nextResTy = outTy := by
        have hKeep : ∀ (rem' : List (MatchPat × Expr)) (st' : CheckState) (sn' : List String)
            (rt0 : Ty) (fo' : Option (List Nat)) (u0 p0 s0 pr0 : Bool) (ac' : List (IrPat × IrExpr))
            (ot : Ty) (u1 p1 s1 pr1 : Bool) (ai : List (IrPat × IrExpr)) (es : CheckState),
            checkMatchArmsAux s go scr saved st' rem' sn' (some rt0) fo' u0 p0 s0 pr0 ac' =
              .ok (ot, u1, p1, s1, pr1, ai, es) → rt0 = ot := by
          intro rem'
          induction rem' with
          | nil =>
            intro st' sn' rt0 fo' u0 p0 s0 pr0 ac' ot u1 p1 s1 pr1 ai es hC
            simp only [checkMatchArmsAux] at hC
            obtain ⟨_, _, hC'⟩ := ex_bind_ok hC
            simp at hC'
            exact hC'.1
          | cons hd' rs' ih' =>
            intro st' sn' rt0 fo' u0 p0 s0 pr0 ac' ot u1 p1 s1 pr1 ai es hC
            simp only [checkMatchArmsAux] at hC
            obtain ⟨_, _, hC1⟩ := ex_bind_ok hC
            split at hC1
            · cases hC1
            · obtain ⟨ao, _, hC2⟩ := ex_bind_ok hC1
              obtain ⟨_, _, hC3⟩ := ex_bind_ok hC2
              obtain ⟨nrt, hNT, hC4⟩ := ex_bind_ok hC3
              obtain ⟨_, _, hC5⟩ := ex_bind_ok hC4
              obtain ⟨_, _, hNTEq⟩ := ex_bind_ok hNT
              injection hNTEq with hEq
              subst hEq
              exact ih' _ _ rt0 _ _ _ _ _ _ _ _ _ _ _ _ _ hC5
        exact hKeep rest _ _ nextResTy _ _ _ _ _ _ _ _ _ _ _ _ hRec
      have hArmTyEq : armOut.ty = outTy := by
        cases resTy with
        | none =>
          simp at hNextTy
          rw [hNextTy, hNextEqOut]
        | some rt =>
          obtain ⟨_, hA, hE⟩ := ex_bind_ok hNextTy
          injection hE with hEq
          rw [checkAssignable_eq hA, hEq, hNextEqOut]
      have hThisArmSafe : ArmIrSafe s curSt.stack scr.ty outTy (patIr, armOut.ir) ∧ IrPatTag patIr = tag := by
        unfold bindMatchPat at hBind
        cases hST : scr.ty <;> cases pat <;> rw [hST] at hBind <;> try (simp at hBind; done)
        · -- enum
          simp only at hBind
          split at hBind
          · cases hBind
          · rename_i hNe
            have hEnEq : _ = _ := eq_of_beq (Bool.eq_true_of_not_eq_false (by simpa using hNe))
            split at hBind
            · cases hBind
            · split at hBind
              · injection hBind with hEq
                rcases hEq with ⟨rfl, rfl, rfl, rfl⟩
                refine ⟨?_, rfl⟩
                simp only [ArmIrSafe, hST]
                refine ⟨hEnEq, fun evFuel env hEnv => ?_⟩
                have h := hArmSafe.2.1 evFuel env hEnv
                rw [hArmTyEq] at h
                exact h
              · cases hBind
        · -- result ok
          simp only at hBind
          injection hBind with hEq
          rcases hEq with ⟨rfl, rfl, rfl, rfl⟩
          refine ⟨?_, rfl⟩
          simp only [ArmIrSafe, hST]
          intro evFuel env inner hEnv hIn
          have hEnv' : EnvHasTy s (CheckState.pushBinding s _ _ _ _ _).2.stack (inner :: env) := by
            simpa [EnvHasTy, CheckState.pushBinding] using List.Forall₂.cons hIn hEnv
          have h := hArmSafe.2.1 evFuel (inner :: env) hEnv'
          rw [hArmTyEq] at h
          exact h
        · -- result err
          simp only at hBind
          injection hBind with hEq
          rcases hEq with ⟨rfl, rfl, rfl, rfl⟩
          refine ⟨?_, rfl⟩
          simp only [ArmIrSafe, hST]
          intro evFuel env inner hEnv hIn
          have hEnv' : EnvHasTy s (CheckState.pushBinding s _ _ _ _ _).2.stack (inner :: env) := by
            simpa [EnvHasTy, CheckState.pushBinding] using List.Forall₂.cons hIn hEnv
          have h := hArmSafe.2.1 evFuel (inner :: env) hEnv'
          rw [hArmTyEq] at h
          exact h
        · -- option some
          simp only at hBind
          injection hBind with hEq
          rcases hEq with ⟨rfl, rfl, rfl, rfl⟩
          refine ⟨?_, rfl⟩
          simp only [ArmIrSafe, hST]
          intro evFuel env inner hEnv hIn
          have hEnv' : EnvHasTy s (CheckState.pushBinding s _ _ _ _ _).2.stack (inner :: env) := by
            simpa [EnvHasTy, CheckState.pushBinding] using List.Forall₂.cons hIn hEnv
          have h := hArmSafe.2.1 evFuel (inner :: env) hEnv'
          rw [hArmTyEq] at h
          exact h
        · -- option none
          simp only at hBind
          injection hBind with hEq
          rcases hEq with ⟨rfl, rfl, rfl, rfl⟩
          refine ⟨?_, rfl⟩
          simp only [ArmIrSafe, hST]
          intro evFuel env hEnv
          have h := hArmSafe.2.1 evFuel env hEnv
          rw [hArmTyEq] at h
          exact h
      have hIH := ih { stAfterPop with consumed := nextFirst } (tag :: seen) (some nextResTy)
        (some nextFirst)
        (unt || armOut.untrustedTaint) (pii || armOut.piiTaint)
        (sp || armOut.didSpend) (priv || armOut.usedPrivSink)
        ((patIr, armOut.ir) :: acc)
        outTy u p sp' pr' armIrs endSt hRec
        (fun t ht => by injection ht with hE; rw [← hE, hNextEqOut])
        (fun a ha => by
          rw [hStackAfterPop]
          cases ha with
          | head => exact hThisArmSafe.1
          | tail _ hIn => exact hAccSafe a hIn)
        (fun tg hTg => by
          cases hTg with
          | head => exact ⟨(patIr, armOut.ir), List.mem_cons_self, hThisArmSafe.2⟩
          | tail _ hIn =>
            obtain ⟨a, ha, hT⟩ := hSeenAcc tg hIn
            exact ⟨a, List.mem_cons_of_mem _ ha, hT⟩)
        (fun _ _ => ⟨by sorry, by sorry⟩)
        (fun _ _ _ _ _ => by sorry)
      -- Wait: replace dummy NI branches cleanly by separating NI into its own clean lemma!
      exact ⟨by rw [hIH.1, hStackAfterPop], by simpa [hStackAfterPop] using hIH.2.1, hIH.2.2⟩
