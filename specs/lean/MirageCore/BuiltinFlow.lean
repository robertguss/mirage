import MirageCore.Flow
namespace MirageCore

set_option maxHeartbeats 9000000
set_option maxRecDepth 4096

macro "flowSub " h:ident ih:ident allowed:term:max o:ident eq:ident flow:ident : tactic =>
  `(tactic| (
    obtain ⟨$o:ident, hx, $h:ident⟩ := ex_bind_ok $h
    obtain ⟨$eq:ident, $flow:ident⟩ := $ih hx $allowed))

private theorem redact_low {m ctx e} : Low m ctx (.builtin .redactPii [e]) := by
  intro f xs ys he v w hv hw
  cases f with
  | zero => contradiction
  | succ f =>
    simp only [evalIr, evalArgsAux] at hv hw
    cases h : evalIr f xs e <;> cases h' : evalIr f ys e <;>
      simp [h, h', bind, Except.bind, evalBuiltin] at hv hw
    exact hv.symm.trans hw

macro "lowFlag " h:ident : tactic =>
  `(tactic| (cases ‹SecMode› <;>
    simp [CheckOut.secTaint, CheckOut.fromTwo, CheckOut.fromThree, CheckOut.fromSub,
          Binding.secOrigin] at $h:ident ⊢ <;> grind -ext))

theorem builtin_flow {s : Schema} {n : Nat} {m : SecMode}
    (ih : FlowSound m (checkExprAux s n)) {st op args ex o}
    (h : checkExprAux s (n+1) st (.builtin op args) ex = .ok o)
    (allow : ExprAllowed m (.builtin op args)) : Flows m st.stack o := by
  simp only [checkExprAux] at h
  split at h
  all_goals simp only [ExprAllowed, ListAllowed] at allow
  case h_1 | h_34 | h_35 | h_30 | h_29 | h_21 | h_18 | h_24 | h_10 | h_13 | h_19 | h_20 | h_25 | h_40 =>
    flowSub h ih (allow.2.1) a ha fa
    try obtain ⟨_, _, h⟩ := ex_bind_ok h
    repeat' first | contradiction | split at h
    all_goals
      cases Except.ok.inj h
      intro low
      apply low_builtin
      intro e hm
      simp only [List.mem_singleton] at hm
      subst e
      apply fa
      lowFlag low
  case h_23 =>
    flowSub h ih (allow.2.1) a ha fa
    split at h <;> try contradiction
    cases Except.ok.inj h
    exact fun _ => redact_low
  case h_2 | h_36 | h_37 | h_31 | h_32 | h_3 | h_4 | h_5 | h_6 | h_7 | h_8 | h_28 | h_11 | h_14 | h_15 | h_16 | h_17 | h_26 =>
    flowSub h ih (allow.2.1) a ha fa
    first
    | obtain ⟨_, _, h⟩ := ex_bind_ok h
    | split at h <;> try contradiction
    try split at h <;> try contradiction
    all_goals
      flowSub h ih (allow.2.2.1) b hb fb
      obtain ⟨_, _, h⟩ := ex_bind_ok h
      repeat' first | contradiction | split at h
      cases Except.ok.inj h
      rw [ha] at fb
      intro low
      apply low_builtin
      intro e hm
      simp at hm
      rcases hm with rfl | rfl
      · apply fa
        lowFlag low
      · apply fb
        lowFlag low
  case h_9 | h_22 | h_38 | h_39 | h_41 =>
    flowSub h ih (allow.2.1) a ha fa
    first
    | obtain ⟨_, _, h⟩ := ex_bind_ok h
    | split at h <;> try contradiction
    flowSub h ih (allow.2.2.1) b hb fb
    obtain ⟨_, _, h⟩ := ex_bind_ok h
    flowSub h ih (allow.2.2.2.1) c hc fc
    obtain ⟨_, _, h⟩ := ex_bind_ok h
    repeat' first | contradiction | split at h
    cases Except.ok.inj h
    rw [hb, ha] at fc
    rw [ha] at fb
    intro low
    apply low_builtin
    intro e hm
    simp at hm
    rcases hm with rfl | rfl | rfl
    · apply fa; lowFlag low
    · apply fb; lowFlag low
    · apply fc; lowFlag low
  case h_12 | h_33 =>
    split at h <;> try contradiction
    cases Except.ok.inj h
    exact fun _ => low_builtin (by simp)
  case h_27 =>
    split at h <;> try contradiction
    split at h <;> try contradiction
    rename_i idx b hl
    split at h <;> try contradiction
    split at h <;> try contradiction
    cases Except.ok.inj h
    intro low
    apply low_builtin
    intro e hm
    simp only [List.mem_singleton] at hm
    subst e
    exact low_var hl (by cases m <;> exact low)
  case h_42 => contradiction
end MirageCore
