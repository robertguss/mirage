import MirageCore.TypeSafety

namespace MirageCore

/-! Relational safety. Agreement is conditional on two successful evaluations.
An error on either side is outside this observation model. -/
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
  | .intLit _ | .boolLit _ | .strLit _ | .bytesLit _ | .var _ | .enumLit _ _ | .optionNone => True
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
     | .camel, .sanitizeAlnum | .camel, .sanitizeIntRange
     | .camel, .validateAlnum | .camel, .validateIntRange => False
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

mutual
theorem pii_allowed : ∀ e, ExprAllowed .pii e
  | .intLit _ | .boolLit _ | .strLit _ | .bytesLit _ | .var _ | .enumLit _ _ | .optionNone => by simp [ExprAllowed]
  | .unary _ e | .fieldAccess e _ | .resultOk e | .resultErr e | .optionSome e => by
    simp only [ExprAllowed]; exact pii_allowed e
  | .binary _ l r | .letE _ _ l r => by
    simp only [ExprAllowed]; exact ⟨pii_allowed l, pii_allowed r⟩
  | .ifE c t e => by
    simp only [ExprAllowed]; exact ⟨pii_allowed c, pii_allowed t, pii_allowed e⟩
  | .forFold _ l r _ _ a b => by
    simp only [ExprAllowed]; exact ⟨pii_allowed l, pii_allowed r, pii_allowed a, pii_allowed b⟩
  | .matchE e arms => by simp only [ExprAllowed]; exact ⟨pii_allowed e, pii_arms arms⟩
  | .recordLit _ fs => by simp only [ExprAllowed]; exact pii_fields fs
  | .recordSpread _ b fs => by simp only [ExprAllowed]; exact ⟨pii_allowed b, pii_fields fs⟩
  | .builtin op args => by simp only [ExprAllowed]; exact ⟨trivial, pii_args args⟩
theorem pii_args : ∀ es, ListAllowed .pii es
  | [] => by simp [ListAllowed]
  | e::es => by simp only [ListAllowed]; exact ⟨pii_allowed e, pii_args es⟩
theorem pii_arms : ∀ es, ArmsAllowed .pii es
  | [] => by simp [ArmsAllowed]
  | (_,e)::es => by simp only [ArmsAllowed]; exact ⟨pii_allowed e, pii_arms es⟩
theorem pii_fields : ∀ es, FieldsAllowed .pii es
  | [] => by simp [FieldsAllowed]
  | (_,e)::es => by simp only [FieldsAllowed]; exact ⟨pii_allowed e, pii_fields es⟩
end

inductive LowEnv (m : SecMode) : List Binding → List Val → List Val → Prop where
  | nil : LowEnv m [] [] []
  | cons {b bs x y xs ys} : (Binding.secOrigin m b = false → x = y) →
      LowEnv m bs xs ys → LowEnv m (b::bs) (x::xs) (y::ys)

def Agree {α : Type} (x y : Except ErrCode α) : Prop :=
  ∀ ⦃a b⦄, x = .ok a → y = .ok b → a = b

theorem Agree.refl {α} (v : Except ErrCode α) : Agree v v :=
  fun {_ _} ha hb => Except.ok.inj (ha.symm.trans hb)

theorem Agree.bind {α β} {x y : Except ErrCode α} {f g : α → Except ErrCode β}
    (h : Agree x y) (next : ∀ a, Agree (f a) (g a)) :
    Agree (x >>= f) (y >>= g) := by
  intro a b ha hb
  obtain ⟨v, hv, ha⟩ := ex_bind_ok ha
  obtain ⟨w, hw, hb⟩ := ex_bind_ok hb
  cases h hv hw
  exact next v ha hb

def Low (m : SecMode) (ctx : List Binding) (e : IrExpr) : Prop :=
  ∀ f {xs ys}, LowEnv m ctx xs ys → Agree (evalIr f xs e) (evalIr f ys e)

def Flows (m : SecMode) (ctx : List Binding) (o : CheckOut) : Prop :=
  CheckOut.secTaint m o = false → Low m ctx o.ir

def FlowSound (m : SecMode) (go : CheckState → Expr → Option Ty → Except ErrCode CheckOut) : Prop :=
  ∀ {st e ex o}, go st e ex = .ok o → ExprAllowed m e →
    o.state.stack = st.stack ∧ Flows m st.stack o

variable {m : SecMode} {ctx : List Binding}

theorem low_var {name idx b} (hl : lookupBindingAux ctx name 0 = some (idx,b))
    (h : Binding.secOrigin m b = false) : Low m ctx (.var idx) := by
  intro f xs ys he
  have aux : ∀ {off i}, lookupBindingAux ctx name off = some (i,b) →
      i ≥ off ∧ xs[i-off]? = ys[i-off]? := by
    clear hl
    induction he with
    | nil => simp [lookupBindingAux]
    | cons hx _ ih =>
      intro off i hh
      simp only [lookupBindingAux] at hh
      split at hh
      · simp only [Option.some.injEq, Prod.mk.injEq] at hh
        obtain ⟨rfl,rfl⟩ := hh
        simp [hx h]
      · obtain ⟨hg, eq⟩ := ih hh
        rw [show i - off = (i - (off+1)) + 1 by omega]
        exact ⟨by omega, eq⟩
  have eq := (aux hl).2
  simp only [Nat.sub_zero] at eq
  cases f <;> simp only [evalIr, eq] <;> exact Agree.refl _

theorem low_let {b : Binding} {a e}
    (ha : Binding.secOrigin m b = false → Low m ctx a)
    (he : Low m (b::ctx) e) : Low m ctx (.letE a e) := by
  intro f xs ys h v w hv hw
  cases f with
  | zero => contradiction
  | succ f =>
    simp only [evalIr] at hv hw
    obtain ⟨x,hx,hv⟩ := ex_bind_ok hv
    obtain ⟨y,hy,hw⟩ := ex_bind_ok hw
    exact he f (.cons (fun eq => ha eq f h hx hy) h) hv hw

theorem low_builtin {op args} (h : ∀ e ∈ args, Low m ctx e) :
    Low m ctx (.builtin op args) := by
  intro f xs ys he
  cases f with
  | zero => exact Agree.refl _
  | succ f =>
    simp only [evalIr]
    apply Agree.bind _ (fun _ => Agree.refl _)
    induction args with
    | nil => exact Agree.refl _
    | cons a args ih =>
      simp only [evalArgsAux]
      exact Agree.bind (h a (.head _) f he) (fun _ =>
        Agree.bind (ih (fun e hm => h e (.tail _ hm))) (fun _ => Agree.refl _))

end MirageCore
