import MirageCore.Soundness

namespace MirageCore
set_option maxHeartbeats 2000000
variable {s : Schema} {n : Nat}

theorem let_safe (ih : Sound s (checkExprAux s n)) {st name ann v body ex o}
    (h : checkExprAux s (n+1) st (.letE name ann v body) ex = .ok o) :
    o.state.stack = st.stack ∧ Typed s st.stack o.ir o.ty := by
  simp only [checkExprAux] at h
  subcheck h ih a ha ta
  cases ann <;> simp only at h
  case' some => obtain ⟨⟨⟩, _, h⟩ := ex_bind_ok h
  all_goals
    subcheck h ih b hb tb
    split at h <;> try contradiction
    cases Except.ok.inj h
    refine ⟨by simp [CheckState.popBinding, hb, CheckState.pushBinding, ha], ?_⟩
    simp only [CheckState.pushBinding, ha] at tb
    intro f env he
    cases f with
    | zero => exact True.intro
    | succ f =>
      simp only [evalIr]
      runSub ta f he hv
      exact tb f _ (.cons hv he)

theorem if_safe (ih : Sound s (checkExprAux s n)) {st c t e ex o}
    (h : checkExprAux s (n+1) st (.ifE c t e) ex = .ok o) :
    o.state.stack = st.stack ∧ Typed s st.stack o.ir o.ty := by
  simp only [checkExprAux] at h
  subcheck h ih a ha ta
  assign h ta
  split at h
  all_goals
    subcheck h ih b hb tb
    subcheck h ih d hd td
    obtain ⟨⟨⟩, heq, h⟩ := ex_bind_ok h
    obtain ⟨_, hm, h⟩ := ex_bind_ok h
    cases Except.ok.inj hm
    simp only [hb, ha] at hd td
    rw [ha] at tb
    first | rw [checkAssignable_eq heq] at td
    repeat' first | contradiction | split at h
    startEval h hd f env he
    simp only [evalIr]
    runSub ta f he hv
    cases hv
    simp only [bind, Except.bind, Val.asBool]
    split <;> first | exact tb f env he | exact td f env he | rw [checkAssignable_eq heq]; first | exact tb f env he | exact td f env he

private theorem loop_safe {ctx env acc i step} {idx a : Binding}
    (hi : idx.ty = .int) (ht : Typed s (a :: idx :: ctx) step a.ty)
    (he : EnvHasTy s ctx env) (ha : ValHasTy s acc a.ty) (f k : Nat) :
    Safe s a.ty (evalForLoopAux (evalIr f) env step k i acc) := by
  induction k generalizing i acc with
  | zero => exact ha
  | succ k rec =>
    have hs : EnvHasTy s (a :: idx :: ctx) (acc :: .int i :: env) :=
      .cons ha (.cons (by rw [hi]; exact .int) he)
    simp only [evalForLoopAux]
    runSub ht f hs hv
    exact rec hv

theorem fold_safe (ih : Sound s (checkExprAux s n)) {st i lo hi cap a init step ex o}
    (h : checkExprAux s (n+1) st (.forFold i lo hi cap a init step) ex = .ok o) :
    o.state.stack = st.stack ∧ Typed s st.stack o.ir o.ty := by
  simp only [checkExprAux] at h
  split at h <;> try contradiction
  subcheck h ih l hl tl
  assign h tl
  subcheck h ih u hu tu
  assign h tu
  subcheck h ih b hb tb
  split at h <;> try contradiction
  subcheck h ih d hd td
  assign h td
  simp only [CheckState.pushBinding, hb, hu, hl] at hd td
  rw [hu, hl] at tb
  rw [hl] at tu
  repeat' first | contradiction | split at h
  cases Except.ok.inj h
  refine ⟨by simp [CheckState.popBinding, hd], ?_⟩
  intro f env he
  cases f with
  | zero => exact True.intro
  | succ f =>
    simp only [evalIr]
    runSub tl f he vl
    cases vl
    simp only [bind, Except.bind, Val.asInt]
    runSub tu f he vu
    cases vu
    simp only
    split <;> split
    all_goals first
      | exact True.intro
      | runSub tb f he vb
        exact loop_safe rfl td he vb f _

end MirageCore
