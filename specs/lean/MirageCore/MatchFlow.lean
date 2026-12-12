import MirageCore.RecordFlow
namespace MirageCore

variable {s : Schema} {m : SecMode} {ctx : List Binding}

private def LowArm (m : SecMode) (ctx : List Binding) (a : IrPat × IrExpr) : Prop :=
  ∀ f {xs ys}, LowEnv m ctx xs ys → ∀ v rest,
    Agree (evalMatchArmsAux (evalIr f) xs v rest) (evalMatchArmsAux (evalIr f) ys v rest) →
    Agree (evalMatchArmsAux (evalIr f) xs v (a :: rest)) (evalMatchArmsAux (evalIr f) ys v (a :: rest))

private theorem arm_flow {st scr pat p k pushed next} {o : CheckOut} {last}
    (hb : bindMatchPat s st scr pat = .ok (p,k,pushed,next))
    (hs : o.state.stack = next.stack) (ht : Flows m next.stack o)
    (hp : (match pushed with
        | none => Except.ok o.state
        | some (bid, isBud) =>
          let popped := o.state.popBinding
          if isBud && !popped.isConsumed bid then .error ErrCode.L002_BUDGET_LEAKED
          else .ok popped) = .ok last) :
    last.stack = st.stack ∧ (CheckOut.secTaint m o = false → LowArm m st.stack (p,o.ir)) := by
  unfold bindMatchPat at hb
  split at hb <;> try contradiction
  · split at hb <;> try contradiction
    split at hb <;> try contradiction
    split at hb <;> try contradiction
    cases Except.ok.inj hb
    cases Except.ok.inj hp
    refine ⟨hs, ?_⟩
    intro low f xs ys he v rest cont
    cases v <;> try exact cont
    simp only [evalMatchArmsAux]
    split <;> first | exact cont | exact ht low f he
  all_goals
    cases Except.ok.inj hb
    simp only at hp
    try split at hp <;> try contradiction
    cases Except.ok.inj hp
    refine ⟨by simp [CheckState.popBinding, hs], ?_⟩
    intro low f xs ys he v rest cont
    cases v <;> first
      | exact cont
      | exact ht low f he
      | exact ht low f (.cons (fun _ => rfl) he)

private theorem arms_flow {go} (ih : FlowSound m go)
    {scr saved cur rem seen ty first u p sp pr acc t u' p' sp' pr' arms last}
    (h : checkMatchArmsAux s go scr saved cur rem seen ty first u p sp pr acc =
      .ok (t,u',p',sp',pr',arms,last))
    (allow : ArmsAllowed m rem)
    (hl : Clean m u' p') :
    Clean m u p ∧ ∀ a ∈ arms, a ∈ acc ∨ LowArm m cur.stack a := by
  induction rem generalizing cur seen ty first u p sp pr acc with
  | nil =>
    simp only [checkMatchArmsAux] at h
    obtain ⟨_, _, h⟩ := ex_bind_ok h
    split at h <;> try contradiction
    obtain ⟨rfl,rfl,rfl,rfl,rfl,rfl,rfl⟩ := h
    exact ⟨hl, fun _ h => .inl (List.mem_reverse.mp h)⟩
  | cons head rest rec =>
    obtain ⟨pat, body⟩ := head
    simp only [ArmsAllowed] at allow
    simp only [checkMatchArmsAux] at h
    obtain ⟨⟨patIr,k,pushed,next⟩, hb, h⟩ := ex_bind_ok h
    split at h <;> try contradiction
    flowSub h ih (allow.1) arm eq ht
    obtain ⟨after, hp, h⟩ := ex_bind_ok h
    obtain ⟨_, _, h⟩ := ex_bind_ok h
    obtain ⟨_, _, h⟩ := ex_bind_ok h
    obtain ⟨hstack, harm⟩ := arm_flow hb eq ht hp
    obtain ⟨hj, hs⟩ := rec h allow.2
    obtain ⟨hc, ho⟩ := clean_join hj
    change after.stack = cur.stack at hstack
    simp only [hstack] at hs
    refine ⟨hc, ?_⟩
    intro a hm
    rcases hs a hm with hm | h
    · cases hm with
      | head => exact .inr (harm ho)
      | tail _ hm => exact .inl hm
    · exact .inr h

private theorem agree_arms {arms : List (IrPat × IrExpr)} {xs ys}
    (ha : ∀ a ∈ arms, LowArm m ctx a) (f : Nat) (he : LowEnv m ctx xs ys) (v : Val) :
    Agree (evalMatchArmsAux (evalIr f) xs v arms) (evalMatchArmsAux (evalIr f) ys v arms) := by
  induction arms with
  | nil => exact Agree.refl _
  | cons a arms ih =>
    exact ha a (.head _) f he v arms (ih (fun b hm => ha b (.tail _ hm)))

theorem match_flow {n st scr arms ex o} (ih : FlowSound m (checkExprAux s n))
    (h : checkExprAux s (n+1) st (.matchE scr arms) ex = .ok o)
    (allow : ExprAllowed m (.matchE scr arms)) : Flows m st.stack o := by
  simp only [ExprAllowed] at allow
  simp only [checkExprAux] at h
  split at h <;> try contradiction
  flowSub h ih (allow.1) a ha fa
  obtain ⟨⟨ty,u,p,sp,pr,irs,last⟩, har, h⟩ := ex_bind_ok h
  split at h <;> try contradiction
  split at h <;> try contradiction
  cases Except.ok.inj h
  intro low f xs ys he
  have hc : Clean m u p := by cases m <;> exact low
  obtain ⟨hs, haux⟩ := arms_flow ih har allow.2 hc
  rw [ha] at haux
  cases f with
  | zero => exact Agree.refl _
  | succ f =>
    simp only [evalIr]
    exact Agree.bind (fa (by cases m <;> exact hs) f he)
      (agree_arms (fun a hm => (haux a hm).resolve_left (by simp)) f he)

end MirageCore
