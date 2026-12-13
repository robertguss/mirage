import MirageCore.Soundness

namespace MirageCore
set_option maxHeartbeats 1000000

private def tag : IrPat → String
  | .enumVariant _ v => v
  | .ok => "Ok"
  | .err => "Err"
  | .none => "None"
  | .some => "Some"

private def variant : Val → String
  | .enum _ v => v
  | .resultOk _ => "Ok"
  | .resultErr _ => "Err"
  | .optionNone => "None"
  | .optionSome _ => "Some"
  | _ => ""

variable {s : Schema} {ctx : List Binding} {t scrTy : Ty}

private theorem covered {seen v} (hv : ValHasTy s v scrTy)
    (h : verifyExhaustive s scrTy seen = .ok ()) : variant v ∈ seen := by
  unfold verifyExhaustive at h
  split at h <;> try contradiction
  · cases hv with
    | enum he hm =>
      rw [he] at h
      simp only at h
      split at h <;> try contradiction
      rename_i hall
      exact List.contains_iff_mem.mp (List.all_eq_true.mp hall _ (List.contains_iff_mem.mp hm))
  all_goals
    split at h <;> try contradiction
    rename_i both
    simp only [Bool.and_eq_true, List.contains_iff_mem] at both
    cases hv <;> first | exact both.1 | exact both.2

-- Each arm either produces a correctly typed result or continues with a
-- strictly shorter list. The latter is allowed only for a different tag.
private def Arm (s : Schema) (ctx : List Binding) (scrTy t : Ty) (a : IrPat × IrExpr) : Prop :=
  ∀ f env v rest, EnvHasTy s ctx env → ValHasTy s v scrTy →
    (variant v ≠ tag a.1 → Safe s t (evalMatchArmsAux (evalIr f) env v rest)) →
    Safe s t (evalMatchArmsAux (evalIr f) env v (a :: rest))

private theorem bound_arm {st scr pat p k pushed next} {o : CheckOut} {last}
    (hb : bindMatchPat s st scr pat = .ok (p,k,pushed,next))
    (hs : o.state.stack = next.stack) (ht : Typed s next.stack o.ir o.ty)
    (hp : (match pushed with
        | none => Except.ok o.state
        | some (bid, isBud) =>
          let popped := o.state.popBinding
          if isBud && !popped.isConsumed bid then .error ErrCode.L002_BUDGET_LEAKED
          else .ok popped) = .ok last) :
    last.stack = st.stack ∧ tag p = k ∧ Arm s st.stack scr.ty o.ty (p,o.ir) := by
  unfold bindMatchPat at hb
  split at hb <;> try contradiction
  · split at hb <;> try contradiction
    split at hb <;> try contradiction
    split at hb <;> try contradiction
    cases Except.ok.inj hb
    cases Except.ok.inj hp
    refine ⟨hs, rfl, ?_⟩
    intro f env v rest he hv cont
    have hty : ∃ en, scr.ty = .enum en := by exact ⟨_, by assumption⟩
    obtain ⟨_, eq⟩ := hty
    rw [eq] at hv
    cases hv
    simp only [evalMatchArmsAux]
    split
    · exact ht f env he
    · apply cont
      simp_all only [variant, tag, beq_iff_eq, ne_eq]
      exact Ne.symm (by assumption)
  all_goals
    rename_i hty
    cases Except.ok.inj hb
    simp only at hp
    try split at hp <;> try contradiction
    cases Except.ok.inj hp
    refine ⟨by simp [CheckState.popBinding, hs], rfl, ?_⟩
    intro f env v rest he hv cont
    rw [hty] at hv
    cases hv <;> first
      | exact ht f env he
      | exact ht f _ (.cons (by assumption) he)
      | exact cont (by simp [variant, tag])

private theorem arms_safe {go} (ih : Sound s go)
    {scr saved cur rem seen ty first u p sp pr acc u' p' sp' pr' arms last}
    (h : checkMatchArmsAux s go scr saved cur rem seen ty first u p sp pr acc =
      .ok (t,u',p',sp',pr',arms,last))
    (ha : ∀ a ∈ acc, ∃ r, ty = some r ∧ Arm s cur.stack scr.ty r a)
    (hs : ∀ k ∈ seen, ∃ a ∈ acc, tag a.1 = k) :
    last.stack = cur.stack ∧ (∀ a ∈ arms, Arm s cur.stack scr.ty t a) ∧
    (∀ v, ValHasTy s v scr.ty → ∃ a ∈ arms, tag a.1 = variant v) := by
  induction rem generalizing cur seen ty first u p sp pr acc with
  | nil =>
    simp only [checkMatchArmsAux] at h
    obtain ⟨⟨⟩, he, h⟩ := ex_bind_ok h
    split at h <;> try contradiction
    rename_i hty
    obtain ⟨rfl,rfl,rfl,rfl,rfl,rfl,rfl⟩ := h
    refine ⟨rfl, ?_, ?_⟩
    · intro a hm
      obtain ⟨r, hr, ht⟩ := ha a (List.mem_reverse.mp hm)
      cases Option.some.inj hr
      exact ht
    · intro v hv
      obtain ⟨a, hm, hk⟩ := hs _ (covered hv he)
      exact ⟨a, List.mem_reverse.mpr hm, hk⟩
  | cons head rest rec =>
    obtain ⟨pat, body⟩ := head
    simp only [checkMatchArmsAux] at h
    obtain ⟨⟨patIr, k, pushed, next⟩, hb, h⟩ := ex_bind_ok h
    split at h <;> try contradiction
    subcheck h ih arm eq ht
    obtain ⟨after, hp, h⟩ := ex_bind_ok h
    obtain ⟨nextTy, hr, h⟩ := ex_bind_ok h
    obtain ⟨outer, _, h⟩ := ex_bind_ok h
    obtain ⟨hstack, htag, harm⟩ := bound_arm hb eq ht hp
    have htEq : nextTy = arm.ty ∧ (∀ r, ty = some r → r = nextTy) := by
      cases ty <;> simp only at hr
      · cases Except.ok.inj hr
        exact ⟨rfl, by simp⟩
      · obtain ⟨⟨⟩, hc, hr⟩ := ex_bind_ok hr
        cases Except.ok.inj hr
        exact ⟨(checkAssignable_eq hc).symm, by simp⟩
    change after.stack = cur.stack at hstack
    have hrec := rec h
    simp only [hstack] at hrec
    apply hrec
    · intro a hm
      cases hm with
      | head => exact ⟨_, rfl, by rw [htEq.1]; exact harm⟩
      | tail _ hm =>
        obtain ⟨r, hty, hgood⟩ := ha a hm
        exact ⟨r, by rw [htEq.2 r hty], hgood⟩
    · intro key hm
      cases hm with
      | head => exact ⟨_, .head _, htag⟩
      | tail _ hm =>
        obtain ⟨a, hmem, heq⟩ := hs key hm
        exact ⟨a, .tail _ hmem, heq⟩

private theorem eval_arms {arms : List (IrPat × IrExpr)} {env v}
    (f : Nat) (he : EnvHasTy s ctx env) (hv : ValHasTy s v scrTy)
    (ha : ∀ a ∈ arms, Arm s ctx scrTy t a)
    (hc : ∃ a ∈ arms, tag a.1 = variant v) :
    Safe s t (evalMatchArmsAux (evalIr f) env v arms) := by
  induction arms with
  | nil => simp at hc
  | cons a rest ih =>
    apply ha a (.head _) f env v rest he hv
    intro hn
    apply ih (fun b h => ha b (.tail _ h))
    obtain ⟨b, hm, hb⟩ := hc
    cases hm with
    | head => exact False.elim (hn hb.symm)
    | tail _ hm => exact ⟨b, hm, hb⟩

theorem match_safe {n st scr arms ex o} (ih : Sound s (checkExprAux s n))
    (h : checkExprAux s (n+1) st (.matchE scr arms) ex = .ok o) :
    o.state.stack = st.stack ∧ Typed s st.stack o.ir o.ty := by
  simp only [checkExprAux] at h
  split at h <;> try contradiction
  subcheck h ih a ha ta
  obtain ⟨⟨ty,u,p,sp,pr,irs,last⟩, har, h⟩ := ex_bind_ok h
  obtain ⟨hs, hsaf, hc⟩ := arms_safe ih har (by simp) (by simp)
  rw [ha] at hs hsaf
  split at h <;> try contradiction
  split at h <;> try contradiction
  startEval h hs f env he
  simp only [evalIr]
  runSub ta f he hv
  exact eval_arms f he hv hsaf (hc _ hv)

end MirageCore
