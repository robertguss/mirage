import MirageCore.BuiltinFlow
namespace MirageCore

set_option maxHeartbeats 2000000
variable {s : Schema} {m : SecMode} {ctx : List Binding} {rd : RecordDef}

def Clean (m : SecMode) (u p : Bool) : Prop :=
  (match m with | .pii => p | .camel => u) = false

theorem clean_join {u p} {o : CheckOut}
    (h : Clean m (u || o.untrustedTaint) (p || o.piiTaint)) :
    Clean m u p ∧ CheckOut.secTaint m o = false := by
  cases m <;> simp [Clean, CheckOut.secTaint] at h ⊢ <;> exact h

private def Supplied (m : SecMode) (ctx : List Binding) (xs : List (String × CheckOut)) : Prop :=
  ∀ kv ∈ xs, Flows m ctx kv.2

private theorem record_supplied {go} (ih : FlowSound m go) {rem st acc xs last}
    (h : checkRecordFieldsAux s rd go st rem acc = .ok (xs, last))
    (allow : FieldsAllowed m rem) (hp : Supplied m st.stack acc) :
    last.stack = st.stack ∧ Supplied m st.stack xs := by
  induction rem generalizing st acc with
  | nil =>
    simp only [checkRecordFieldsAux, Except.ok.injEq, Prod.mk.injEq] at h
    obtain ⟨rfl, rfl⟩ := h
    exact ⟨rfl, hp⟩
  | cons head rest rec =>
    obtain ⟨k, e⟩ := head
    simp only [checkRecordFieldsAux] at h
    split at h <;> try contradiction
    rename_i hf
    split at h <;> try contradiction
    simp only [FieldsAllowed] at allow
    flowSub h ih (allow.1) o ho flow
    obtain ⟨⟨⟩, ha, h⟩ := ex_bind_ok h
    have hp' : Supplied m o.state.stack ((k,o)::acc) := by
      rw [ho]
      intro pair hm
      cases hm with
      | head => exact flow
      | tail _ hm => exact hp _ hm
    obtain ⟨hs, hx⟩ := rec h allow.2 hp'
    rw [ho] at hs hx
    exact ⟨hs, hx⟩

private theorem spread_supplied {go} (ih : FlowSound m go) {rem st acc xs last}
    (h : checkSpreadOvsAux s rd go st rem acc = .ok (xs, last))
    (allow : FieldsAllowed m rem) (hp : Supplied m st.stack acc) :
    last.stack = st.stack ∧ Supplied m st.stack xs := by
  induction rem generalizing st acc with
  | nil =>
    simp only [checkSpreadOvsAux, Except.ok.injEq, Prod.mk.injEq] at h
    obtain ⟨rfl, rfl⟩ := h
    exact ⟨rfl, hp⟩
  | cons head rest rec =>
    obtain ⟨k, e⟩ := head
    simp only [checkSpreadOvsAux] at h
    split at h <;> try contradiction
    rename_i hf
    split at h <;> try contradiction
    split at h <;> try contradiction
    simp only [FieldsAllowed] at allow
    flowSub h ih (allow.1) o ho flow
    obtain ⟨⟨⟩, ha, h⟩ := ex_bind_ok h
    have hp' : Supplied m o.state.stack ((k,o)::acc) := by
      rw [ho]
      intro pair hm
      cases hm with
      | head => exact flow
      | tail _ hm => exact hp _ hm
    obtain ⟨hs, hx⟩ := rec h allow.2 hp'
    rw [ho] at hs hx
    exact ⟨hs, hx⟩

private theorem assembled_low {xs fields acc u p sp pr es u' p' sp' pr'}
    (hp : Supplied m ctx xs)
    (ha : assembleRecordAux xs fields acc u p sp pr = .ok (es,u',p',sp',pr'))
    (hl : Clean m u' p') :
    Clean m u p ∧ ∀ a ∈ es, a ∈ acc ∨ Low m ctx a.2 := by
  induction fields generalizing acc u p sp pr with
  | nil =>
    simp only [assembleRecordAux, Except.ok.injEq, Prod.mk.injEq] at ha
    obtain ⟨rfl,rfl,rfl,rfl,rfl⟩ := ha
    exact ⟨hl, fun _ h => .inl (List.mem_reverse.mp h)⟩
  | cons head rest ih =>
    obtain ⟨k,t⟩ := head
    simp only [assembleRecordAux] at ha
    split at ha <;> try contradiction
    rename_i hfind
    obtain ⟨hj, hs⟩ := ih ha
    obtain ⟨hc, ho⟩ := clean_join hj
    refine ⟨hc, ?_⟩
    intro a hm
    rcases hs a hm with hm | h
    · cases hm with
      | head => exact .inr (hp _ (List.mem_of_find?_eq_some hfind) ho)
      | tail _ hm => exact .inl hm
    · exact .inr h

private theorem agree_fields {es : List (String × IrExpr)} {xs ys f}
    (h : ∀ a ∈ es, Agree (evalIr f xs a.2) (evalIr f ys a.2)) :
    Agree (evalFieldsAux (evalIr f) xs es) (evalFieldsAux (evalIr f) ys es) := by
  induction es with
  | nil => exact Agree.refl _
  | cons head rest ih =>
    obtain ⟨k,e⟩ := head
    simp only [evalFieldsAux]
    exact Agree.bind (h _ (.head _)) (fun _ =>
      Agree.bind (ih (fun a ha => h a (.tail _ ha))) (fun _ => Agree.refl _))

theorem record_flow {n st rn fields ex o} (ih : FlowSound m (checkExprAux s n))
    (h : checkExprAux s (n+1) st (.recordLit rn fields) ex = .ok o)
    (allow : ExprAllowed m (.recordLit rn fields)) : Flows m st.stack o := by
  simp only [checkExprAux] at h
  split at h <;> try contradiction
  obtain ⟨⟨xs, last⟩, hx, h⟩ := ex_bind_ok h
  obtain ⟨⟨es,u,p,sp,pr⟩, ha, h⟩ := ex_bind_ok h
  cases Except.ok.inj h
  simp only [ExprAllowed] at allow
  obtain ⟨_, hp⟩ := record_supplied ih hx allow (by intro a hm; cases hm)
  intro low f vs ws he
  have hc : Clean m u p := by cases m <;> exact low
  have hs := (assembled_low hp ha hc).2
  cases f with
  | zero => exact Agree.refl _
  | succ f =>
    simp only [evalIr]
    apply Agree.bind _ (fun _ => Agree.refl _)
    exact agree_fields (fun a hm => ((hs a hm).resolve_left (by simp)) f he)

-- Overrides can disregard a secret base when every field is replaced. As
-- soon as any field is inherited the checker also requires a low base.
private theorem spread_agree {xs fields acc u p sp pr any iu ip}
    {es u' p' sp' pr' any' iu' ip'} {vs ws x y f} {b : Binding}
    (hp : Supplied m (b::ctx) xs)
    (he : LowEnv m (b::ctx) (x::vs) (y::ws))
    (ha : assembleSpreadAux s xs fields acc u p sp pr any iu ip =
      (es,u',p',sp',pr',any',iu',ip'))
    (hl : Clean m u' p') (hb : any' = true → x = y) :
    Clean m u p ∧ (any = true → x = y) ∧
    ∀ a ∈ es, a ∈ acc ∨ Agree (evalIr f (x::vs) a.2) (evalIr f (y::ws) a.2) := by
  induction fields generalizing acc u p sp pr any iu ip with
  | nil =>
    simp only [assembleSpreadAux, Prod.mk.injEq] at ha
    obtain ⟨rfl,rfl,rfl,rfl,rfl,rfl,rfl,rfl⟩ := ha
    exact ⟨hl, hb, fun _ h => .inl (List.mem_reverse.mp h)⟩
  | cons head rest ih =>
    obtain ⟨k,t⟩ := head
    simp only [assembleSpreadAux] at ha
    split at ha
    · rename_i hfind
      obtain ⟨hj, hb', hs⟩ := ih ha
      obtain ⟨hc, ho⟩ := clean_join hj
      refine ⟨hc, hb', ?_⟩
      intro a hm
      rcases hs a hm with hm | h
      · cases hm with
        | head => exact .inr (hp _ (List.mem_of_find?_eq_some hfind) ho f he)
        | tail _ hm => exact .inl hm
      · exact .inr h
    · obtain ⟨hc, eq, hs⟩ := ih ha
      cases eq rfl
      refine ⟨hc, fun _ => rfl, ?_⟩
      intro a hm
      rcases hs a hm with hm | h
      · cases hm with
        | head =>
          right
          cases f with
          | zero => exact Agree.refl _
          | succ f => cases f <;> exact Agree.refl _
        | tail _ hm => exact .inl hm
      · exact .inr h

theorem spread_flow {n st rn base fields ex o} (ih : FlowSound m (checkExprAux s n))
    (h : checkExprAux s (n+1) st (.recordSpread rn base fields) ex = .ok o)
    (allow : ExprAllowed m (.recordSpread rn base fields)) : Flows m st.stack o := by
  simp only [checkExprAux] at h
  simp only [ExprAllowed] at allow
  split at h <;> try contradiction
  rename_i rd hr
  flowSub h ih (allow.1) b eb fb
  obtain ⟨_, _, h⟩ := ex_bind_ok h
  obtain ⟨⟨xs, last⟩, hx, h⟩ := ex_bind_ok h
  cases Except.ok.inj h
  obtain ⟨_, hp⟩ := spread_supplied ih hx allow.2 (by intro a hm; cases hm)
  simp only [CheckState.pushBinding, eb] at hp
  generalize ha : assembleSpreadAux s xs rd.fields [] false false b.didSpend b.usedPrivSink false false false = res
  obtain ⟨es,u,p,sp,pr,any,iu,ip⟩ := res
  intro low f vs ws he v w hv hw
  cases f with
  | zero => contradiction
  | succ f =>
    simp only [evalIr] at hv hw
    obtain ⟨x, hx, hv⟩ := ex_bind_ok hv
    obtain ⟨y, hy, hw⟩ := ex_bind_ok hw
    have hlow : Clean m u p := by unfold Clean; lowFlag low
    have hb : any = true → x = y := by
      intro hi
      exact fb (by lowFlag low) f he hx hy
    have hxy : ∀ g, ∀ a ∈ es, Agree (evalIr g (x::vs) a.2) (evalIr g (y::ws) a.2) := by
      intro g a hm
      have hs := spread_agree (f := g) hp (.cons (fun eq =>
        fb (by lowFlag eq) f he hx hy) he) ha hlow hb
      exact (hs.2.2 a hm).resolve_left (by simp)
    cases f with
    | zero => contradiction
    | succ f =>
      simp only [evalIr] at hv hw
      exact Agree.bind (agree_fields (hxy f)) (fun _ => Agree.refl _) hv hw

end MirageCore
