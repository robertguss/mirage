import MirageCore.Syntax
import MirageCore.Checker
import MirageCore.Eval

namespace MirageCore

/-! Type safety for the executable checker and evaluator. The checker and evaluator
use independent fuel. Running out of evaluator fuel is a permitted trap. -/

theorem ex_bind_ok {α β ε : Type} {x : Except ε α} {f : α → Except ε β} {v : β}
    (h : (x >>= f) = .ok v) : ∃ a, x = .ok a ∧ f a = .ok v := by
  cases x with
  | error e => simp [bind, Except.bind] at h
  | ok a => exact ⟨a, rfl, h⟩

theorem checkAssignable_eq {s : Schema} {got expected : Ty}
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
  | bytes {x} : ValHasTy s (.bytes x) .bytes
  | str {x} : ValHasTy s (.str x) .str
  | budget {n} : ValHasTy s (.budget n) .budget
  | trusted {v t} : ValHasTy s v t → ValHasTy s v (.trusted t)
  | untrusted {v t} : ValHasTy s v t → ValHasTy s v (.untrusted t)
  | pii {v t} : ValHasTy s v t → ValHasTy s v (.pii t)
  | optionSome {v t} : ValHasTy s v t → ValHasTy s (.optionSome v) (.option t)
  | optionNone {t} : ValHasTy s .optionNone (.option t)
  | resultOk {v okT errT} : ValHasTy s v okT → ValHasTy s (.resultOk v) (.result okT errT)
  | resultErr {v okT errT} : ValHasTy s v errT → ValHasTy s (.resultErr v) (.result okT errT)
  | map {xs kind el} : OrderedKeys xs →
      (∀ p ∈ xs, p.1 = p.2.1.text ∧ p.2.1.kind = kind) →
      (∀ p ∈ xs, ValHasTy s p.2.2 el) → ValHasTy s (.map xs) (.map kind el)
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

inductive EnvHasTy (s : Schema) : List Binding → List Val → Prop where
  | nil : EnvHasTy s [] []
  | cons {b v bs vs} : ValHasTy s v b.ty → EnvHasTy s bs vs → EnvHasTy s (b :: bs) (v :: vs)

theorem lookup_envHasTy {s : Schema} {stack : List Binding} {env : List Val}
    (hEnv : EnvHasTy s stack env) :
    ∀ {name idx b}, lookupBindingAux stack name 0 = some (idx, b) →
      ∃ v, env[idx]? = some v ∧ ValHasTy s v b.ty := by
  have aux : ∀ {st : List Binding} {ev : List Val} {off : Nat} {name : String} {idx : Nat} {b : Binding},
      EnvHasTy s st ev →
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
  exact ⟨v, by simpa using hAt, hTy⟩


theorem fieldsHaveTy_find {s : Schema} {fts : List (String × Ty)} {fvs : List (String × Val)}
    {k : String} {ty : Ty} (h : FieldsHaveTy s fts fvs)
    (hf : (fts.find? (fun p => p.1 == k)).map Prod.snd = some ty) :
    ∃ v, fvs.find? (fun p => p.1 == k) = some (k, v) ∧ ValHasTy s v ty := by
  induction fts generalizing fvs with
  | nil => simp at hf
  | cons a ts ih =>
    cases h with | @cons name t v _ vs hv hr =>
      by_cases he : name = k
      · subst name
        simp at hf
        subst t
        exact ⟨v, by simp, hv⟩
      · simp only [List.find?, beq_eq_false_iff_ne.mpr he] at hf ⊢
        exact ih hr hf

def Safe (s : Schema) (t : Ty) : Except ErrCode Val → Prop
  | .ok v => ValHasTy s v t
  | .error e => IsRuntimeTrap e

def Typed (s : Schema) (ctx : List Binding) (ir : IrExpr) (ty : Ty) : Prop :=
  ∀ f env, EnvHasTy s ctx env → Safe s ty (evalIr f env ir)

def Sound (s : Schema) (go : CheckState → Expr → Option Ty → Except ErrCode CheckOut) : Prop :=
  ∀ {st e ex o}, go st e ex = .ok o → o.state.stack = st.stack ∧ Typed s st.stack o.ir o.ty

theorem Typed.run {s ctx ir t env} (ht : Typed s ctx ir t) (f : Nat) (he : EnvHasTy s ctx env) :
    (∃ v, evalIr f env ir = .ok v ∧ ValHasTy s v t) ∨
    (∃ err, evalIr f env ir = .error err ∧ IsRuntimeTrap err) := by
  have h := ht f env he
  cases heq : evalIr f env ir <;> rw [heq] at h
  · exact .inr ⟨_, rfl, h⟩
  · exact .inl ⟨_, rfl, h⟩

theorem typed_var {s : Schema} {st : CheckState} {name i b}
    (hl : st.lookup name = some (i, b)) : Typed s st.stack (.var i) b.ty := by
  intro f env he
  obtain ⟨v, hi, hv⟩ := lookup_envHasTy he hl
  cases f <;> simp [evalIr, hi, Safe, IsRuntimeTrap, hv]

set_option maxHeartbeats 4000000
set_option maxRecDepth 4096

-- Invert a successful monadic check, retaining the subexpression induction result.
macro "subcheck " h:ident ih:ident o:ident eq:ident ht:ident : tactic =>
  `(tactic| (
    obtain ⟨$o:ident, hsub, $h:ident⟩ := ex_bind_ok $h
    obtain ⟨$eq:ident, $ht:ident⟩ := $ih hsub))
macro "assign " h:ident ht:ident : tactic =>
  `(tactic| (
    obtain ⟨⟨⟩, ha, $h:ident⟩ := ex_bind_ok $h
    rw [checkAssignable_eq ha] at $ht:ident))
macro "runSub " ht:ident f:ident he:ident hv:ident : tactic =>
  `(tactic| (
    rcases Typed.run $ht $f $he with ⟨v, hval, $hv:ident⟩ | ⟨err, hval, htrap⟩
    rotate_left
    · simp only [hval, bind, Except.bind, Safe, htrap]
    rw [hval]))

macro "startEval " h:ident ref:ident f:ident env:ident he:ident : tactic =>
  `(tactic| (
    cases Except.ok.inj $h
    refine ⟨$ref, ?_⟩
    intro $f:ident $env:ident $he:ident
    cases $f:ident
    · simp [evalIr, Safe, IsRuntimeTrap]
    rename_i $f:ident))


end MirageCore
