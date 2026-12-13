import MirageCore.Soundness

namespace MirageCore

/-- Object keys are strings. Integer keys must round-trip through signed decimal. -/
def KeyKind.decode (kind : KeyKind) (s : String) : Except String MapKey := do
  match kind with
  | .str => pure (.str s)
  | .int =>
    let some n := s.toInt? | throw "invalid integer map key"
    unless inI64 n && toString n == s do throw "invalid integer map key"
    pure (.int n)

theorem decode_int_key {s : String} {k : MapKey} (h : KeyKind.int.decode s = .ok k) :
    ∃ n : Int, k = .int n ∧ inI64 n ∧ toString n = s := by
  simp only [KeyKind.decode] at h
  split at h
  · rename_i n _
    refine ⟨n, ?_⟩
    simp [bind, Except.bind, pure, Except.pure] at h
    split at h <;> simp_all
  · contradiction

/-- Enumeration retains the association list's exact order, including decimal
    text order on integer keys. Every returned key has the declared kind. -/
theorem map_keys_typed_order {s : Schema} {kind : KeyKind} {el : Ty}
    {xs : List (String × MapKey × Val)} (typed : ValHasTy s (.map xs) (.map kind el)) :
    ∃ keys : List MapKey,
      evalBuiltin .mapKeys [.map xs] = .ok (.list (keys.map MapKey.val)) ∧
      keys.map MapKey.text = xs.map Prod.fst ∧
      (∀ k ∈ keys, k.kind = kind) ∧ (keys.map MapKey.text).Pairwise (· < ·) := by
  cases typed with
  | map ordered names _ =>
    let keys := xs.map fun p => p.2.1
    have same : keys.map MapKey.text = xs.map Prod.fst := by
      unfold keys
      rw [List.map_map]
      exact List.map_congr_left fun p hp => (names p hp).1.symm
    refine ⟨keys, ?_, same, ?_, ?_⟩
    · simp [evalBuiltin, keys, Function.comp_def]
    · intro k hk
      obtain ⟨p, hp, rfl⟩ := List.mem_map.mp hk
      exact (names p hp).2
    · rw [same, List.pairwise_map]
      exact ordered

/-- A key returned by map_keys can always be used to read its entry. -/
theorem map_keys_lookup {s : Schema} {kind : KeyKind} {el : Ty}
    {xs : List (String × MapKey × Val)} {keys : List Val} {k : Val}
    (typed : ValHasTy s (.map xs) (.map kind el))
    (listed : evalBuiltin .mapKeys [.map xs] = .ok (.list keys)) (hk : k ∈ keys) :
    ∃ v, evalBuiltin .mapLookup [.map xs, k] = .ok (.optionSome v) := by
  cases typed with
  | map _ names _ =>
    simp only [evalBuiltin, Except.ok.injEq, Val.list.injEq] at listed
    subst keys
    obtain ⟨p, hp, rfl⟩ := List.mem_map.mp hk
    cases found : xs.lookup p.1 with
    | none =>
      have ne := List.lookup_eq_none_iff.mp found p hp
      simp at ne
    | some entry =>
      exact ⟨entry.2, by simp [evalBuiltin, bind, Except.bind, ← (names p hp).1, found]⟩

end MirageCore
