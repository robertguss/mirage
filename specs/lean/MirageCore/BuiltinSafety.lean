import MirageCore.Soundness

namespace MirageCore

set_option maxHeartbeats 8000000
set_option maxRecDepth 4096

-- Invert checked arguments in evaluation order. Only successful arguments
-- advance to the next one. Each trap is propagated by the evaluator.
macro "oneArg " h:ident ha:ident ta:ident va:ident : tactic =>
  `(tactic| (
    startEval $h $ha f env he
    simp only [CheckOut.fromSub, evalIr, evalArgsAux]
    runSub $ta f he $va))
macro "twoArgs " h:ident ha:ident ta:ident hb:ident tb:ident va:ident vb:ident : tactic =>
  `(tactic| (
    rw [($ha)] at $hb:ident $tb:ident
    startEval $h $hb f env he
    simp only [CheckOut.fromTwo, evalIr, evalArgsAux]
    runSub $ta f he $va
    runSub $tb f he $vb))

private theorem typed_key {s kind x} (hx : ValHasTy s x (KeyKind.ty kind)) :
    ∃ k : MapKey, k.kind = kind ∧ x = k.val := by
  cases kind <;> cases hx
  · exact ⟨.str _, rfl, rfl⟩
  · exact ⟨.int _, rfl, rfl⟩

private theorem lookup_typed {s el} {xs : List (String × MapKey × Val)} {k v}
    (ht : ∀ p ∈ xs, ValHasTy s p.2.2 el) (found : xs.lookup k = some v) :
    ValHasTy s v.2 el := by
  obtain ⟨before, after, rfl, _⟩ := List.lookup_eq_some_iff.mp found
  exact ht (k, v) (by simp)

private theorem insert_typed {s kind el} {xs : List (String × MapKey × Val)} {k : MapKey} {v}
    (ordered : OrderedKeys xs) (keys : ∀ p ∈ xs, p.1 = p.2.1.text ∧ p.2.1.kind = kind)
    (ht : ∀ p ∈ xs, ValHasTy s p.2.2 el) (hk : k.kind = kind) (hv : ValHasTy s v el) :
    ValHasTy s (.map (mapInsert k.text (k, v) xs)) (.map kind el) := by
  apply ValHasTy.map (mapInsert_ordered _ _ ordered)
  · intro p hp
    rcases mapInsert_mem hp with rfl | hm
    · exact ⟨rfl, hk⟩
    · exact keys p hm
  · intro p hp
    rcases mapInsert_mem hp with rfl | hm
    · exact hv
    · exact ht p hm

theorem builtin_safe {s : Schema} {n : Nat} (ih : Sound s (checkExprAux s n))
    {st op args ex o} (h : checkExprAux s (n+1) st (.builtin op args) ex = .ok o) :
    o.state.stack = st.stack ∧ Typed s st.stack o.ir o.ty := by
  simp only [checkExprAux] at h
  split at h
  case h_1 | h_30 | h_29 =>
    subcheck h ih a ha ta
    assign h ta
    oneArg h ha ta va
    cases va
    exact ValHasTy.int
  case h_2 | h_32 | h_3 | h_4 | h_5 | h_6 | h_7 | h_8 | h_28 =>
    subcheck h ih a ha ta
    assign h ta
    subcheck h ih b hb tb
    assign h tb
    repeat' first | contradiction | split at h
    twoArgs h ha ta hb tb va vb
    cases va
    cases vb
    first
    | exact ValHasTy.bool
    | exact ValHasTy.str
    | exact ValHasTy.int
    | simp only [bind, Except.bind, evalBuiltin, Val.asInt]; split
      · exact True.intro
      · exact ValHasTy.budget
  case h_31 =>
    subcheck h ih a ha ta
    assign h ta
    subcheck h ih b hb tb
    assign h tb
    twoArgs h ha ta hb tb va vb
    cases va
    cases vb
    simp only [bind, Except.bind, evalBuiltin]
    split
    · exact True.intro
    · split <;> first | exact ValHasTy.int | exact True.intro
  case h_9 | h_22 =>
    subcheck h ih a ha ta
    assign h ta
    subcheck h ih b hb tb
    assign h tb
    subcheck h ih c hc tc
    assign h tc
    repeat' first | contradiction | split at h
    rw [hb, ha] at hc tc
    rw [ha] at tb
    startEval h hc f env he
    simp only [CheckOut.fromThree, evalIr, evalArgsAux]
    runSub ta f he va
    runSub tb f he vb
    runSub tc f he vc
    cases va
    cases vb
    cases vc
    try cases ‹ValHasTy _ _ .int›
    simp only [bind, Except.bind, evalBuiltin, Val.asInt]
    split
    · exact True.intro
    · first | exact ValHasTy.int | exact ValHasTy.trusted .int
  case h_10 | h_13 | h_19 | h_20 | h_23 | h_25 =>
    subcheck h ih a ha ta
    split at h <;> try contradiction
    all_goals
      rename_i hty
      rw [hty] at ta
      repeat' first | contradiction | split at h
      oneArg h ha ta va
      cases va <;> first
      | exact ValHasTy.bool
      | exact ValHasTy.int
      | exact ValHasTy.str
      | assumption
      | cases ‹ValHasTy _ _ .bytes›; first | exact ValHasTy.int | exact ValHasTy.pii .int
      | cases ‹ValHasTy _ _ .str›; first | exact ValHasTy.int | exact ValHasTy.pii .int
  case h_11 | h_14 | h_15 | h_16 | h_17 =>
    subcheck h ih a ha ta
    split at h <;> try contradiction
    rename_i hty
    rw [hty] at ta
    try split at h <;> try contradiction
    subcheck h ih b hb tb
    assign h tb
    twoArgs h ha ta hb tb va vb
    cases va <;> first
      | exact vb
      | exact ValHasTy.bool
      | simpa only [bind, Except.bind, evalBuiltin, Safe] using (by assumption : ValHasTy _ _ _)
      | apply ValHasTy.list
        simp only [List.mem_append, List.mem_singleton]
        intro x hx
        rcases hx with hx | rfl
        · exact (by assumption : ∀ v ∈ _, ValHasTy _ v _) x hx
        · assumption
      | cases vb
        simp only [bind, Except.bind, evalBuiltin, Val.asInt]
        split
        · first | exact True.intro | exact ValHasTy.optionNone
        · split
          · rename_i hx
            have hm := List.mem_of_getElem? hx
            have hv := (by assumption : ∀ v ∈ _, ValHasTy _ v _) _ hm
            first | exact hv | exact ValHasTy.optionSome hv
          · first | exact True.intro | exact ValHasTy.optionNone
  case h_12 =>
    split at h <;> try contradiction
    cases Except.ok.inj h
    refine ⟨rfl, ?_⟩
    intro f env he
    cases f
    · exact True.intro
    · exact ValHasTy.list (by simp)
  case h_18 | h_24 =>
    subcheck h ih a ha ta
    repeat' first | contradiction | split at h
    oneArg h ha ta va
    first | exact ValHasTy.trusted va | exact ValHasTy.pii va
  case h_21 =>
    subcheck h ih a ha ta
    assign h ta
    split at h <;> try contradiction
    oneArg h ha ta va
    cases va
    cases ‹ValHasTy _ _ .str›
    exact ValHasTy.trusted .str
  case h_26 =>
    subcheck h ih a ha ta
    split at h <;> try contradiction
    split at h <;> try contradiction
    all_goals
      subcheck h ih b hb tb
      assign h tb
      twoArgs h ha ta hb tb va vb
      exact ValHasTy.pii .bool
  case h_27 =>
    split at h <;> try contradiction
    split at h <;> try contradiction
    rename_i idx b hl
    split at h <;> try contradiction
    rename_i ht
    split at h <;> try contradiction
    have ta := typed_var (s := s) hl
    have heq : b.ty = .budget := by
      cases hb : b.ty <;> rw [hb] at ht <;> first | rfl | exact absurd rfl ht
    rw [heq] at ta
    have ha : st.stack = st.stack := rfl
    oneArg h ha ta va
    cases va
    exact ValHasTy.int
  case h_33 =>
    split at h <;> try contradiction
    cases Except.ok.inj h
    refine ⟨rfl, ?_⟩
    intro f env he
    cases f
    · exact True.intro
    · exact ValHasTy.map (by simp [OrderedKeys]) (by simp) (by simp)
  case h_34 | h_35 =>
    subcheck h ih a ha ta
    split at h <;> try contradiction
    rename_i hty
    rw [hty] at ta
    oneArg h ha ta va
    cases va with
    | map ordered keys ht =>
      first
      | exact ValHasTy.int
      | apply ValHasTy.list
        intro x hx
        obtain ⟨p, hp, rfl⟩ := List.mem_map.mp hx
        rw [← (keys p hp).2]
        cases p.2.1
        · exact ValHasTy.str
        · exact ValHasTy.int
  case h_36 | h_37 =>
    subcheck h ih a ha ta
    split at h <;> try contradiction
    rename_i hty
    rw [hty] at ta
    subcheck h ih b hb tb
    assign h tb
    twoArgs h ha ta hb tb va vb
    obtain ⟨k, hk, rfl⟩ := typed_key vb
    cases va with
    | @map xs _ _ ordered keys ht =>
      simp only [bind, Except.bind, evalBuiltin, MapKey.asMapKey_val, Safe]
      first
      | exact ValHasTy.bool
      | cases found : xs.lookup k.text with
        | none => exact ValHasTy.optionNone
        | some v => exact ValHasTy.optionSome (lookup_typed ht found)
  case h_38 | h_39 =>
    subcheck h ih a ha ta
    split at h <;> try contradiction
    rename_i hty
    rw [hty] at ta
    subcheck h ih b hb tb
    assign h tb
    subcheck h ih c hc tc
    assign h tc
    rw [hb, ha] at hc tc
    rw [ha] at tb
    startEval h hc f env he
    simp only [CheckOut.fromThree, evalIr, evalArgsAux]
    runSub ta f he va
    runSub tb f he vb
    runSub tc f he vc
    obtain ⟨k, hk, rfl⟩ := typed_key vb
    cases va with
    | @map xs _ _ ordered keys ht =>
      simp only [bind, Except.bind, evalBuiltin, MapKey.asMapKey_val, Safe]
      first
      | exact insert_typed ordered keys ht hk vc
      | cases found : xs.lookup k.text with
        | none => exact vc
        | some v => exact lookup_typed ht found
  case h_40 =>
    subcheck h ih a ha ta
    assign h ta
    split at h <;> try contradiction
    oneArg h ha ta va
    cases va
    cases ‹ValHasTy _ _ .str›
    simp only [bind, Except.bind, evalBuiltin, Val.asStr]
    split
    · exact ValHasTy.optionSome (ValHasTy.trusted .str)
    · exact ValHasTy.optionNone
  case h_41 =>
    subcheck h ih a ha ta
    assign h ta
    subcheck h ih b hb tb
    assign h tb
    subcheck h ih c hc tc
    assign h tc
    repeat' first | contradiction | split at h
    rw [hb, ha] at hc tc
    rw [ha] at tb
    startEval h hc f env he
    simp only [CheckOut.fromThree, evalIr, evalArgsAux]
    runSub ta f he va
    runSub tb f he vb
    runSub tc f he vc
    cases va
    cases vb
    cases vc
    cases ‹ValHasTy _ _ .int›
    simp only [bind, Except.bind, evalBuiltin, Val.asInt]
    split
    · exact True.intro
    · split
      · exact ValHasTy.optionSome (ValHasTy.trusted .int)
      · exact ValHasTy.optionNone
  case h_42 => contradiction

end MirageCore
