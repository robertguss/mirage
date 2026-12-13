import MirageCore.BuiltinFlow
namespace MirageCore
set_option maxHeartbeats 5000000

variable {s : Schema} {n : Nat} {m : SecMode} {ctx : List Binding}

theorem low_binary {op l r} (hl : Low m ctx l) (hr : Low m ctx r) :
    Low m ctx (.binary op l r) := by
  intro f xs ys he
  cases f with
  | zero => exact Agree.refl _
  | succ f =>
    cases op <;> simp only [evalIr]
    all_goals
      apply Agree.bind (hl f he)
      intro v
      first
      | exact Agree.bind (hr f he) (fun _ => Agree.refl _)
      | apply Agree.bind (Agree.refl _)
        intro b
        split <;> first
          | exact Agree.refl _
          | exact Agree.bind (hr f he) (fun _ => Agree.refl _)

theorem binary_flow (ih : FlowSound m (checkExprAux s n)) {st op l r ex o}
    (h : checkExprAux s (n+1) st (.binary op l r) ex = .ok o)
    (allow : ExprAllowed m (.binary op l r)) : Flows m st.stack o := by
  simp only [checkExprAux] at h
  simp only [ExprAllowed] at allow
  flowSub h ih (allow.1) a ha fa
  flowSub h ih (allow.2) b hb fb
  rw [ha] at fb
  cases op <;> simp only at h
  all_goals
    obtain ⟨_, _, h⟩ := ex_bind_ok h
    first
    | obtain ⟨_, _, h⟩ := ex_bind_ok h
    | split at h <;> try contradiction
      split at h <;> try contradiction
    obtain ⟨_, hh, h⟩ := ex_bind_ok h
    cases Except.ok.inj hh
    cases Except.ok.inj h
    intro low
    exact low_binary (fa (by lowFlag low)) (fb (by lowFlag low))

theorem let_flow (ih : FlowSound m (checkExprAux s n)) {st name ann v body ex o}
    (h : checkExprAux s (n+1) st (.letE name ann v body) ex = .ok o)
    (allow : ExprAllowed m (.letE name ann v body)) : Flows m st.stack o := by
  simp only [checkExprAux] at h
  simp only [ExprAllowed] at allow
  flowSub h ih (allow.1) a ha fa
  cases ann <;> simp only at h
  case' some => obtain ⟨_, _, h⟩ := ex_bind_ok h
  all_goals
    flowSub h ih (allow.2) b hb fb
    split at h <;> try contradiction
    cases Except.ok.inj h
    intro low
    simp only [Flows, CheckState.pushBinding, ha] at fb
    have hbLow : CheckOut.secTaint m b = false := by cases m <;> exact low
    refine low_let ?_ (fb hbLow)
    intro hv
    apply fa
    lowFlag hv

theorem if_flow (ih : FlowSound m (checkExprAux s n)) {st c t e ex o}
    (h : checkExprAux s (n+1) st (.ifE c t e) ex = .ok o)
    (allow : ExprAllowed m (.ifE c t e)) : Flows m st.stack o := by
  simp only [checkExprAux] at h
  simp only [ExprAllowed] at allow
  flowSub h ih (allow.1) a ha fa
  obtain ⟨_, _, h⟩ := ex_bind_ok h
  split at h
  case' h_1 =>
    flowSub h ih (allow.2.2) b hb fb
    flowSub h ih (allow.2.1) d hd fd
  case' h_2 =>
    flowSub h ih (allow.2.1) b hb fb
    flowSub h ih (allow.2.2) d hd fd
  all_goals
    obtain ⟨_, _, h⟩ := ex_bind_ok h
    obtain ⟨_, hm, h⟩ := ex_bind_ok h
    cases Except.ok.inj hm
    simp only [hb, ha] at fd
    rw [ha] at fb
    repeat' first | contradiction | split at h
    cases Except.ok.inj h
    intro low f xs ys he
    cases f with
    | zero => exact Agree.refl _
    | succ f =>
      simp only [evalIr]
      apply Agree.bind (fa (by lowFlag low) f he)
      intro v
      apply Agree.bind (Agree.refl _)
      intro cond
      split <;> first | exact fb (by lowFlag low) f he | exact fd (by lowFlag low) f he

private theorem low_loop {a i : Binding} {step}
    (hs : Low m (a :: i :: ctx) step) {xs ys} (he : LowEnv m ctx xs ys) (f k : Nat)
    (idx : Int) (v : Val) :
    Agree (evalForLoopAux (evalIr f) xs step k idx v)
          (evalForLoopAux (evalIr f) ys step k idx v) := by
  induction k generalizing idx v with
  | zero => exact Agree.refl _
  | succ k rec =>
    simp only [evalForLoopAux]
    exact Agree.bind (hs f (.cons (fun _ => rfl) (.cons (fun _ => rfl) he))) (rec _)

theorem fold_flow (ih : FlowSound m (checkExprAux s n)) {st i lo hi cap a init step ex o}
    (h : checkExprAux s (n+1) st (.forFold i lo hi cap a init step) ex = .ok o)
    (allow : ExprAllowed m (.forFold i lo hi cap a init step)) : Flows m st.stack o := by
  simp only [checkExprAux] at h
  simp only [ExprAllowed] at allow
  split at h <;> try contradiction
  flowSub h ih (allow.1) l hl fl
  obtain ⟨_, _, h⟩ := ex_bind_ok h
  flowSub h ih (allow.2.1) u hu fu
  obtain ⟨_, _, h⟩ := ex_bind_ok h
  flowSub h ih (allow.2.2.1) b hb fb
  split at h <;> try contradiction
  flowSub h ih (allow.2.2.2) d hd fd
  obtain ⟨_, _, h⟩ := ex_bind_ok h
  simp only [CheckState.pushBinding, hb, hu, hl] at fd
  rw [hu, hl] at fb
  rw [hl] at fu
  repeat' first | contradiction | split at h
  cases Except.ok.inj h
  intro low f xs ys he
  cases f with
  | zero => exact Agree.refl _
  | succ f =>
    simp only [evalIr]
    apply Agree.bind (fl (by lowFlag low) f he)
    intro v
    apply Agree.bind (Agree.refl _)
    intro lv
    apply Agree.bind (fu (by lowFlag low) f he)
    intro w
    apply Agree.bind (Agree.refl _)
    intro uv
    split <;> split
    all_goals first
      | exact Agree.refl _
      | apply Agree.bind (fb (by lowFlag low) f he)
        intro acc
        exact low_loop (fd (by lowFlag low)) he _ _ _ _

end MirageCore
