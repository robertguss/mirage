import MirageCore.ControlFlow
import MirageCore.MatchFlow

namespace MirageCore
set_option maxHeartbeats 4000000

/-- Agreement on low bindings is preserved by every checked expression whose
output taint is clear. A trusted output may depend intentionally on untrusted
inputs through a sanitizer, so the integrity result excludes those two ops. -/
theorem checkExprAux_flow {s : Schema} (wf : SchemaWellFormed s) (m : SecMode) (n : Nat) :
    FlowSound m (checkExprAux s n) := by
  induction n with
  | zero =>
    intro st e ex o h
    simp [checkExprAux] at h
  | succ n ih =>
    intro st e ex o h allow
    refine ⟨(checkExprAux_sound wf _ h).1, ?_⟩
    cases e with
    | binary => exact binary_flow ih h allow
    | letE => exact let_flow ih h allow
    | ifE => exact if_flow ih h allow
    | matchE => exact match_flow ih h allow
    | forFold => exact fold_flow ih h allow
    | recordLit => exact record_flow ih h allow
    | recordSpread => exact spread_flow ih h allow
    | builtin => exact builtin_flow ih h allow
    | intLit _ | boolLit _ | strLit _ | bytesLit _ | enumLit _ _ | optionNone =>
      simp only [checkExprAux] at h
      repeat' first | contradiction | split at h
      cases Except.ok.inj h
      intro _ f xs ys he
      cases f <;> exact Agree.refl _
    | var name =>
      simp only [checkExprAux] at h
      split at h <;> try contradiction
      rename_i idx b hl
      repeat' first | contradiction | split at h
      all_goals
        cases Except.ok.inj h
        intro low
        exact low_var hl (by lowFlag low)
    | unary _ _ | resultOk _ | resultErr _ | fieldAccess _ _ | optionSome _ =>
      simp only [ExprAllowed] at allow
      simp only [checkExprAux] at h
      first
      | flowSub h ih allow a ha fa
      | split at h <;> try contradiction
        flowSub h ih allow a ha fa
      repeat' first
        | contradiction
        | obtain ⟨_, _, h⟩ := ex_bind_ok h
        | split at h
      all_goals
        cases Except.ok.inj h
        intro low f xs ys he
        cases f with
        | zero => exact Agree.refl _
        | succ f =>
          simp only [CheckOut.fromSub, evalIr]
          exact Agree.bind (fa (by lowFlag low) f he) (fun _ => Agree.refl _)

theorem checkExprAux_pii_noninterference {s n st e ex o xs ys} (wf : SchemaWellFormed s)
    (h : checkExprAux s n st e ex = .ok o) (low : o.piiTaint = false)
    (he : LowEnv .pii st.stack xs ys) (f : Nat) :
    Agree (evalIr f xs o.ir) (evalIr f ys o.ir) :=
  (checkExprAux_flow wf .pii n h (pii_allowed e)).2 low f he

theorem checkExprAux_camel_integrity {s n st e ex o xs ys} (wf : SchemaWellFormed s)
    (h : checkExprAux s n st e ex = .ok o) (low : o.untrustedTaint = false)
    (allow : ExprAllowed .camel e) (he : LowEnv .camel st.stack xs ys) (f : Nat) :
    Agree (evalIr f xs o.ir) (evalIr f ys o.ir) :=
  (checkExprAux_flow wf .camel n h allow).2 low f he

/-- At a boundary, change only arguments classified high by the checker's
depth-16 schema predicates. The whole argument is high if it contains such a field. -/
inductive InputsAgree (s : Schema) (m : SecMode) :
    List (String × Ty) → List Val → List Val → Prop where
  | nil : InputsAgree s m [] [] []
  | cons {k t x y ps xs ys} :
      (tyContainsSec s m t = false → x = y) → InputsAgree s m ps xs ys →
      InputsAgree s m ((k,t)::ps) (x::xs) (y::ys)

private theorem pushParams_agree {s m ps xs ys vs ws} (ha : InputsAgree s m ps xs ys)
    (st : CheckState) (buds : List Nat) (he : LowEnv m st.stack vs ws) :
    LowEnv m (pushParamsAux s ps st buds).1.stack (xs.reverse ++ vs) (ys.reverse ++ ws) := by
  induction ha generalizing st buds vs ws with
  | nil => exact he
  | cons hx _ ih =>
    simp only [pushParamsAux, List.reverse_cons, List.append_assoc, List.singleton_append]
    refine ih _ _ (.cons ?_ he)
    intro low
    apply hx
    cases m <;> simp [Binding.secOrigin, tyContainsSec] at low ⊢ <;> exact low

private theorem checked_agree {s m} {b : Brick} {ir xs ys}
    (wf : SchemaWellFormed s) (hc : checkBrick s b = .ok ir)
    (allow : ExprAllowed m b.body)
    (visible : match m with
      | .pii => containsPii s b.returnTy = false
      | .camel => containsTrusted s b.returnTy = true)
    (ha : InputsAgree s m b.params xs ys) :
    Agree (evalBrick ir xs) (evalBrick ir ys) := by
  unfold checkBrick at hc
  obtain ⟨out, ho, hc⟩ := ex_bind_ok hc
  obtain ⟨_, _, hc⟩ := ex_bind_ok hc
  split at hc <;> try contradiction
  rename_i hp
  split at hc <;> try contradiction
  rename_i hu
  obtain ⟨_, _, hc⟩ := ex_bind_ok hc
  cases Except.ok.inj hc
  have he := pushParams_agree ha {} [] (vs := []) (ws := []) .nil
  simp only [List.append_nil] at he
  unfold checkExpr at ho
  have hl : CheckOut.secTaint m out = false := by
    cases m
    · simp only at visible
      simpa [CheckOut.secTaint, visible] using hp
    · simp only at visible
      simpa [CheckOut.secTaint, visible] using hu
  exact (checkExprAux_flow wf m _ ho allow).2 hl 2048 he

theorem checkBrick_pii_noninterference {s} {b : Brick} {ir xs ys v w}
    (wf : SchemaWellFormed s) (hc : checkBrick s b = .ok ir)
    (publicOut : containsPii s b.returnTy = false)
    (ha : InputsAgree s .pii b.params xs ys)
    (hx : evalBrick ir xs = .ok v) (hy : evalBrick ir ys = .ok w) : v = w :=
  checked_agree wf hc (pii_allowed b.body) publicOut ha hx hy

theorem checkBrick_camel_integrity {s} {b : Brick} {ir xs ys v w}
    (wf : SchemaWellFormed s) (hc : checkBrick s b = .ok ir)
    (trustedOut : containsTrusted s b.returnTy = true)
    (noSanitizer : ExprAllowed .camel b.body)
    (ha : InputsAgree s .camel b.params xs ys)
    (hx : evalBrick ir xs = .ok v) (hy : evalBrick ir ys = .ok w) : v = w :=
  checked_agree wf hc noSanitizer trustedOut ha hx hy

end MirageCore
