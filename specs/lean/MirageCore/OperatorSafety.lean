import MirageCore.Soundness

namespace MirageCore
set_option maxHeartbeats 4000000
variable {s : Schema} {n : Nat}

theorem unary_safe (ih : Sound s (checkExprAux s n)) {st op e ex o}
    (h : checkExprAux s (n+1) st (.unary op e) ex = .ok o) :
    o.state.stack = st.stack ∧ Typed s st.stack o.ir o.ty := by
  cases op <;> simp only [checkExprAux] at h
  all_goals
    subcheck h ih a ha ta
    assign h ta
    startEval h ha f env he
    simp only [CheckOut.fromSub, evalIr]
    runSub ta f he va
    cases va
    first
    | exact ValHasTy.bool
    | simp only [bind, Except.bind, Val.asInt, checkedI64]
      split
      · rename_i herr
        repeat' first | contradiction | split at herr
        all_goals cases Except.error.inj herr; exact True.intro
      · exact ValHasTy.int

theorem binary_safe (ih : Sound s (checkExprAux s n)) {st op l r ex o}
    (h : checkExprAux s (n+1) st (.binary op l r) ex = .ok o) :
    o.state.stack = st.stack ∧ Typed s st.stack o.ir o.ty := by
  simp only [checkExprAux] at h
  subcheck h ih a ha ta
  subcheck h ih b hb tb
  rw [ha] at hb tb
  cases op <;> simp only at h
  case eq | ne =>
    assign h tb
    split at h <;> try contradiction
    split at h <;> try contradiction
    obtain ⟨_, hh, h⟩ := ex_bind_ok h
    cases Except.ok.inj hh
    startEval h hb f env he
    simp only [CheckOut.fromTwo, evalIr]
    runSub ta f he va
    runSub tb f he vb
    exact ValHasTy.bool
  all_goals
    assign h ta
    assign h tb
    obtain ⟨_, hh, h⟩ := ex_bind_ok h
    cases Except.ok.inj hh
    startEval h hb f env he
    simp only [CheckOut.fromTwo, evalIr]
    runSub ta f he va
    cases va
  case and | or =>
    simp only [bind, Except.bind, Val.asBool]
    split
    · exact ValHasTy.bool
    · runSub tb f he vb
      cases vb
      exact ValHasTy.bool
  all_goals
    runSub tb f he vb
    cases vb
    first
    | exact ValHasTy.bool
    | simp only [bind, Except.bind, Val.asInt, checkedDivI64, checkedRemI64, checkedI64]
      split
      · rename_i herr
        repeat' first | contradiction | split at herr
        all_goals cases Except.error.inj herr; exact True.intro
      · exact ValHasTy.int

end MirageCore
