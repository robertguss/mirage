import MirageCore.BuiltinSafety
import MirageCore.ControlSafety
import MirageCore.MatchSafety
import MirageCore.OperatorSafety
import MirageCore.RecordSafety

namespace MirageCore
set_option maxHeartbeats 4000000

/-- Successful checking preserves the binding stack and compiles to typed IR,
for arbitrary checker fuel and independently chosen evaluation fuel. -/
theorem checkExprAux_sound {s : Schema} (wf : SchemaWellFormed s) (n : Nat) :
    Sound s (checkExprAux s n) := by
  induction n with
  | zero =>
    intro st e ex o h
    simp [checkExprAux] at h
  | succ n ih =>
    intro st e ex o h
    cases e with
    | unary => exact unary_safe ih h
    | binary => exact binary_safe ih h
    | letE => exact let_safe ih h
    | ifE => exact if_safe ih h
    | matchE => exact match_safe ih h
    | forFold => exact fold_safe ih h
    | recordLit => exact record_safe wf ih h
    | recordSpread => exact spread_safe wf ih h
    | builtin => exact builtin_safe ih h
    | intLit _ | boolLit _ | strLit _ | bytesLit _ =>
      simp only [checkExprAux, Except.ok.injEq] at h
      subst o
      refine ⟨rfl, ?_⟩
      intro f env he
      cases f
      · exact True.intro
      · first | exact ValHasTy.int | exact ValHasTy.bool | exact ValHasTy.str | exact ValHasTy.bytes
    | var name =>
      simp only [checkExprAux] at h
      split at h <;> try contradiction
      rename_i idx b hl
      split at h
      · split at h <;> try contradiction
        cases Except.ok.inj h
        refine ⟨?_, typed_var hl⟩
        simp only [CheckState.markConsumed]
        split <;> rfl
      · cases Except.ok.inj h
        exact ⟨rfl, typed_var hl⟩
    | fieldAccess base k =>
      simp only [checkExprAux] at h
      subcheck h ih a ha ta
      split at h <;> try contradiction
      rename_i ht
      rw [ht] at ta
      split at h <;> try contradiction
      rename_i hr
      split at h <;> try contradiction
      rename_i hf
      cases Except.ok.inj h
      exact ⟨ha, typed_field ta hr hf⟩
    | enumLit name v =>
      simp only [checkExprAux] at h
      split at h <;> try contradiction
      rename_i hr
      split at h <;> try contradiction
      rename_i hv
      cases Except.ok.inj h
      refine ⟨rfl, ?_⟩
      intro f env he
      cases f
      · exact True.intro
      · exact ValHasTy.enum hr hv
    | resultOk _ | resultErr _ =>
      simp only [checkExprAux] at h
      split at h <;> try contradiction
      subcheck h ih a ha ta
      assign h ta
      startEval h ha f env he
      simp only [CheckOut.fromSub, evalIr]
      runSub ta f he hv
      first | exact ValHasTy.resultOk hv | exact ValHasTy.resultErr hv
    | optionSome _ =>
      simp only [checkExprAux] at h
      subcheck h ih a ha ta
      split at h
      · obtain ⟨_, _, h⟩ := ex_bind_ok h
        startEval h ha f env he
        simp only [CheckOut.fromSub, evalIr]
        runSub ta f he hv
        exact ValHasTy.optionSome hv
      · startEval h ha f env he
        simp only [CheckOut.fromSub, evalIr]
        runSub ta f he hv
        exact ValHasTy.optionSome hv
    | optionNone =>
      simp only [checkExprAux] at h
      split at h <;> try contradiction
      cases Except.ok.inj h
      refine ⟨rfl, ?_⟩
      intro f env he
      cases f
      · exact True.intro
      · exact ValHasTy.optionNone

theorem checkExprAux_stack_eq {s n st e ex o} (wf : SchemaWellFormed s)
    (h : checkExprAux s n st e ex = .ok o) : o.state.stack = st.stack :=
  (checkExprAux_sound wf n h).1

theorem checkExprAux_type_safety {s n st e ex o env} (wf : SchemaWellFormed s)
    (h : checkExprAux s n st e ex = .ok o) (he : EnvHasTy s st.stack env) (f : Nat) :
    Safe s o.ty (evalIr f env o.ir) :=
  (checkExprAux_sound wf n h).2 f env he

/-- Arguments are supplied in declaration order. -/
inductive ArgsTyped (s : Schema) : List (String × Ty) → List Val → Prop where
  | nil : ArgsTyped s [] []
  | cons {k t v ps vs} : ValHasTy s v t → ArgsTyped s ps vs →
      ArgsTyped s ((k,t)::ps) (v::vs)

theorem pushParams_typed {s : Schema} {ps vs env} (ha : ArgsTyped s ps vs)
    (st : CheckState) (buds : List Nat) (he : EnvHasTy s st.stack env) :
    EnvHasTy s (pushParamsAux s ps st buds).1.stack (vs.reverse ++ env) := by
  induction ha generalizing st buds env with
  | nil => exact he
  | cons hv _ ih =>
    simp only [pushParamsAux, List.reverse_cons, List.append_assoc, List.singleton_append]
    exact ih _ _ (.cons hv he)

/-- For a schema with distinct field names, a checked brick with typed inputs
returns a value of its declared type or a specified arithmetic, bounds, fuel
or budget trap. Runtime type, missing field and failed match errors are excluded. -/
theorem checkBrick_type_safety {s : Schema} {b : Brick} {ir args}
    (wf : SchemaWellFormed s) (hc : checkBrick s b = .ok ir) (ha : ArgsTyped s b.params args) :
    Safe s b.returnTy (evalBrick ir args) := by
  unfold checkBrick at hc
  obtain ⟨out, ho, hc⟩ := ex_bind_ok hc
  obtain ⟨⟨⟩, ht, hc⟩ := ex_bind_ok hc
  split at hc <;> try contradiction
  split at hc <;> try contradiction
  obtain ⟨_, _, hc⟩ := ex_bind_ok hc
  cases Except.ok.inj hc
  have he := pushParams_typed ha {} [] (env := []) .nil
  rw [List.append_nil] at he
  unfold checkExpr at ho
  have ho' := (checkExprAux_sound wf _ ho).2
  rw [checkAssignable_eq ht] at ho'
  exact ho' 2048 _ he

end MirageCore
