import MirageCore.Soundness

namespace MirageCore

variable {s : Schema} {ctx : List Binding} {rn k : String} {rd : RecordDef} {t : Ty}

theorem typed_field {ir : IrExpr} (hb : Typed s ctx ir (.record rn))
    (hr : s.findRecord rn = some rd) (hf : rd.fieldTy k = some t) :
    Typed s ctx (.fieldAccess ir k) t := by
  intro f env he
  cases f with
  | zero => exact True.intro
  | succ f =>
    simp only [evalIr]
    runSub hb f he hv
    cases hv with
    | record hr' hfs =>
      cases Option.some.inj (hr'.symm.trans hr)
      obtain ⟨v, hv, ht⟩ := fieldsHaveTy_find hfs hf
      simp only [bind, Except.bind, hv]
      exact ht

inductive FieldsTyped (s : Schema) (ctx : List Binding) :
    List (String × Ty) → List (String × IrExpr) → Prop where
  | nil : FieldsTyped s ctx [] []
  | cons {k t ir ts es} : Typed s ctx ir t → FieldsTyped s ctx ts es →
      FieldsTyped s ctx ((k,t)::ts) ((k,ir)::es)

theorem typed_record {irs} (hr : s.findRecord rn = some rd)
    (ht : FieldsTyped s ctx rd.fields irs) : Typed s ctx (.recordLit rn irs) (.record rn) := by
  intro f env he
  cases f with
  | zero => exact True.intro
  | succ f =>
    have aux : ∀ {ts es}, FieldsTyped s ctx ts es →
        (∃ vs, evalFieldsAux (evalIr f) env es = .ok vs ∧ FieldsHaveTy s ts vs) ∨
        (∃ e, evalFieldsAux (evalIr f) env es = .error e ∧ IsRuntimeTrap e) := by
      intro ts es hs
      induction hs with
      | nil => exact .inl ⟨[], rfl, .nil⟩
      | cons ha _ ih =>
        simp only [evalFieldsAux]
        rcases ha.run f he with ⟨v, h, hv⟩ | ⟨e, h, ht⟩ <;> rw [h]
        · rcases ih with ⟨vs, heq, hvs⟩ | ⟨e, heq, ht⟩ <;> rw [heq]
          · exact .inl ⟨_, rfl, .cons hv hvs⟩
          · exact .inr ⟨e, rfl, ht⟩
        · exact .inr ⟨e, rfl, ht⟩
    simp only [evalIr]
    rcases aux ht with ⟨vs, h, hv⟩ | ⟨e, h, ht⟩ <;> rw [h]
    · exact ValHasTy.record hr hv
    · exact ht

private def Provided (s : Schema) (ctx : List Binding) (rd : RecordDef)
    (xs : List (String × CheckOut)) : Prop :=
  ∀ k o, (k,o) ∈ xs → rd.fieldTy k = some o.ty ∧ Typed s ctx o.ir o.ty

private theorem provided_find {xs o key} (hp : Provided s ctx rd xs)
    (hf : xs.find? (fun p => p.1 == k) = some (key,o)) (ht : rd.fieldTy k = some t) :
    Typed s ctx o.ir t := by
  have found := List.find?_some hf
  have eq : key = k := eq_of_beq found
  subst key
  obtain ⟨h, ho⟩ := hp _ _ (List.mem_of_find?_eq_some hf)
  cases Option.some.inj (ht.symm.trans h)
  exact ho

-- Both passes check supplied fields in the caller's context. Their only
-- difference is that overrides cannot discard a linear budget.

private theorem record_provided {go} (ih : Sound s go) {rem st acc xs last}
    (h : checkRecordFieldsAux s rd go st rem acc = .ok (xs, last))
    (hp : Provided s st.stack rd acc) :
    last.stack = st.stack ∧ Provided s st.stack rd xs := by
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
    subcheck h ih o ho typed
    obtain ⟨⟨⟩, ha, h⟩ := ex_bind_ok h
    have hp' : Provided s o.state.stack rd ((k,o)::acc) := by
      rw [ho]
      intro key out hm
      cases hm with
      | head => exact ⟨by rw [checkAssignable_eq ha]; exact hf, typed⟩
      | tail _ hm => exact hp _ _ hm
    obtain ⟨hs, hx⟩ := rec h hp'
    rw [ho] at hs hx
    exact ⟨hs, hx⟩

private theorem spread_provided {go} (ih : Sound s go) {rem st acc xs last}
    (h : checkSpreadOvsAux s rd go st rem acc = .ok (xs, last))
    (hp : Provided s st.stack rd acc) :
    last.stack = st.stack ∧ Provided s st.stack rd xs := by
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
    subcheck h ih o ho typed
    obtain ⟨⟨⟩, ha, h⟩ := ex_bind_ok h
    have hp' : Provided s o.state.stack rd ((k,o)::acc) := by
      rw [ho]
      intro key out hm
      cases hm with
      | head => exact ⟨by rw [checkAssignable_eq ha]; exact hf, typed⟩
      | tail _ hm => exact hp _ _ hm
    obtain ⟨hs, hx⟩ := rec h hp'
    rw [ho] at hs hx
    exact ⟨hs, hx⟩

private theorem assemble_record {xs fields acc u p sp pr es u' p' sp' pr'}
    (hp : Provided s ctx rd xs)
    (hf : ∀ k t, (k,t) ∈ fields → rd.fieldTy k = some t)
    (ha : assembleRecordAux xs fields acc u p sp pr = .ok (es,u',p',sp',pr')) :
    ∃ tail, es = acc.reverse ++ tail ∧ FieldsTyped s ctx fields tail := by
  induction fields generalizing acc u p sp pr with
  | nil =>
    simp only [assembleRecordAux, Except.ok.injEq, Prod.mk.injEq] at ha
    exact ⟨[], by simp [ha.1], .nil⟩
  | cons head rest ih =>
    obtain ⟨k, t⟩ := head
    simp only [assembleRecordAux] at ha
    split at ha <;> try contradiction
    rename_i hfind
    have ht := provided_find hp hfind (hf k t (.head _))
    obtain ⟨tail, he, hs⟩ := ih (fun a b h => hf a b (.tail _ h)) ha
    exact ⟨_, by simpa using he, .cons ht hs⟩

private theorem assemble_spread {xs fields acc u p sp pr any iu ip}
    (hp : Provided s ctx rd xs)
    (hb : Typed s ctx (.var 0) (.record rn))
    (hr : s.findRecord rn = some rd)
    (hf : ∀ k t, (k,t) ∈ fields → rd.fieldTy k = some t) :
    ∃ tail, (assembleSpreadAux s xs fields acc u p sp pr any iu ip).1 = acc.reverse ++ tail ∧
      FieldsTyped s ctx fields tail := by
  induction fields generalizing acc u p sp pr any iu ip with
  | nil => exact ⟨[], by simp [assembleSpreadAux], .nil⟩
  | cons head rest ih =>
    obtain ⟨k, t⟩ := head
    have ht := hf k t (.head _)
    have next := fun (a : List (String × IrExpr)) u p sp pr any iu ip =>
      ih (acc := a) (u := u) (p := p) (sp := sp) (pr := pr) (any := any) (iu := iu) (ip := ip)
        (fun i j h => hf i j (.tail _ h))
    simp only [assembleSpreadAux]
    split
    · rename_i key o hfind
      obtain ⟨tail, he, hs⟩ := next ((k,o.ir)::acc) (u || o.untrustedTaint) (p || o.piiTaint)
        (sp || o.didSpend) (pr || o.usedPrivSink) any iu ip
      exact ⟨_, by simpa using he, .cons (provided_find hp hfind ht) hs⟩
    · obtain ⟨tail, he, hs⟩ := next ((k,.fieldAccess (.var 0) k)::acc) u p sp pr true
        (iu || containsUntrusted s t) (ip || containsPii s t)
      exact ⟨_, by simpa using he, .cons (typed_field hb hr ht) hs⟩

theorem record_safe {n st fields ex o} (wf : SchemaWellFormed s)
    (ih : Sound s (checkExprAux s n))
    (h : checkExprAux s (n+1) st (.recordLit rn fields) ex = .ok o) :
    o.state.stack = st.stack ∧ Typed s st.stack o.ir o.ty := by
  simp only [checkExprAux] at h
  split at h <;> try contradiction
  rename_i rd hr
  obtain ⟨⟨xs, last⟩, hx, h⟩ := ex_bind_ok h
  obtain ⟨⟨es,u,p,sp,pr⟩, ha, h⟩ := ex_bind_ok h
  cases Except.ok.inj h
  obtain ⟨hs, hp⟩ := record_provided ih hx (by intro k o hm; cases hm)
  obtain ⟨tail, he, ht⟩ := assemble_record hp (fun _ _ => fieldTy_of_mem wf hr) ha
  subst es
  exact ⟨hs, typed_record hr ht⟩

theorem spread_safe {n st base fields ex o} (wf : SchemaWellFormed s)
    (ih : Sound s (checkExprAux s n))
    (h : checkExprAux s (n+1) st (.recordSpread rn base fields) ex = .ok o) :
    o.state.stack = st.stack ∧ Typed s st.stack o.ir o.ty := by
  simp only [checkExprAux] at h
  split at h <;> try contradiction
  rename_i rd hr
  subcheck h ih b eb tb
  assign h tb
  obtain ⟨⟨xs, last⟩, hx, h⟩ := ex_bind_ok h
  cases Except.ok.inj h
  obtain ⟨hs, hp⟩ := spread_provided ih hx (by intro k o hm; cases hm)
  simp only [CheckState.pushBinding, eb] at hp hs
  refine ⟨by simp only [CheckState.popBinding, hs, List.tail_cons], ?_⟩
  have zero : Typed s (b.state.pushBinding s "$spread" (.record rn) b.untrustedTaint b.piiTaint).2.stack
      (.var 0) (.record rn) := by
    intro f env he
    cases he with
    | cons hv _ =>
      cases f
      · exact True.intro
      · exact hv
  simp only [CheckState.pushBinding, eb] at zero
  obtain ⟨tail, heq, ht⟩ := assemble_spread (acc := []) (u := false) (p := false)
    (sp := b.didSpend) (pr := b.usedPrivSink) (any := false) (iu := false) (ip := false)
    hp zero hr (fun _ _ => fieldTy_of_mem wf hr)
  intro f env he
  cases f with
  | zero => exact True.intro
  | succ f =>
    simp only [evalIr]
    runSub tb f he hv
    have recTy := typed_record hr ht
    simp only [List.reverse_nil, List.nil_append] at heq
    rw [← heq] at recTy
    exact recTy f _ (.cons hv he)

end MirageCore
