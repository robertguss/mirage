import MirageCore.Syntax

namespace MirageCore

/-- The ordered association list models iteration over Rust's BTreeMap, ordered by the stored key text for both key kinds. -/
def mapInsert (key : String) (v : α) : List (String × α) → List (String × α)
  | [] => [(key, v)]
  | (k, x) :: xs =>
    if key = k then (key, v) :: xs
    else if key < k then (key, v) :: (k, x) :: xs
    else (k, x) :: mapInsert key v xs

theorem mapInsert_mem {key : String} {v : α} {xs : List (String × α)} {p}
    (h : p ∈ mapInsert key v xs) : p = (key, v) ∨ p ∈ xs := by
  induction xs with
  | nil => simpa [mapInsert] using h
  | cons pair xs ih =>
    obtain ⟨k, x⟩ := pair
    rw [mapInsert] at h
    split at h
    · exact (List.mem_cons.mp h).imp_right (List.mem_cons_of_mem _)
    · split at h
      · simpa using h
      · rcases List.mem_cons.mp h with rfl | hm
        · exact .inr List.mem_cons_self
        · exact (ih hm).imp_right (List.mem_cons_of_mem _)

theorem mapInsert_lookup (key : String) (v : α) (xs : List (String × α)) :
    (mapInsert key v xs).lookup key = some v := by
  induction xs with
  | nil => simp [mapInsert]
  | cons pair xs ih =>
    obtain ⟨k, x⟩ := pair
    rw [mapInsert]
    split
    · simp
    · rename_i ne
      split <;> simp [List.lookup_cons, beq_eq_false_iff_ne.mpr ne, ih]

theorem mapInsert_other {key other : String} (ne : other ≠ key) (v : α)
    (xs : List (String × α)) :
    (mapInsert key v xs).lookup other = xs.lookup other := by
  induction xs with
  | nil => simp [mapInsert, List.lookup_cons, beq_eq_false_iff_ne.mpr ne]
  | cons pair xs ih =>
    obtain ⟨k, x⟩ := pair
    rw [mapInsert]
    split
    · subst k; simp [List.lookup_cons, beq_eq_false_iff_ne.mpr ne]
    · split <;> simp [List.lookup_cons, beq_eq_false_iff_ne.mpr ne, ih]

def OrderedKeys (xs : List (String × α)) : Prop :=
  xs.Pairwise (fun a b => a.1 < b.1)

theorem mapInsert_ordered (key : String) (v : α) {xs : List (String × α)}
    (ordered : OrderedKeys xs) : OrderedKeys (mapInsert key v xs) := by
  unfold OrderedKeys at *
  induction xs with
  | nil => simp [mapInsert]
  | cons pair xs ih =>
    obtain ⟨k, x⟩ := pair
    obtain ⟨head, tail⟩ := List.pairwise_cons.mp ordered
    rw [mapInsert]
    split
    · subst k; exact List.pairwise_cons.mpr ⟨head, tail⟩
    · rename_i ne
      split
      · rename_i lt
        refine List.pairwise_cons.mpr ⟨?_, List.pairwise_cons.mpr ⟨head, tail⟩⟩
        intro p hp
        rcases List.mem_cons.mp hp with rfl | hm
        · exact lt
        · exact Std.lt_trans lt (head _ hm)
      · rename_i ge
        refine List.pairwise_cons.mpr ⟨?_, ih tail⟩
        intro p hp
        rcases mapInsert_mem hp with rfl | hm
        · change k < key; grind
        · exact head _ hm

/-- Replacing a key preserves size. Only a fresh key increases it. -/
theorem mapInsert_length (key : String) (v : α) {xs : List (String × α)}
    (ordered : OrderedKeys xs) :
    (mapInsert key v xs).length = xs.length + if (xs.lookup key).isSome then 0 else 1 := by
  unfold OrderedKeys at ordered
  induction xs with
  | nil => simp [mapInsert]
  | cons pair xs ih =>
    obtain ⟨k, x⟩ := pair
    obtain ⟨head, tail⟩ := List.pairwise_cons.mp ordered
    rw [mapInsert]
    split
    · subst k; simp
    · rename_i ne
      simp only [List.lookup_cons, beq_eq_false_iff_ne.mpr ne]
      split
      · rename_i lt
        have missing : xs.lookup key = none := by
          cases h : xs.lookup key with
          | none => rfl
          | some y =>
            obtain ⟨before, after, eq, _⟩ := List.lookup_eq_some_iff.mp h
            have gt : k < key := head (key, y) (by simp [eq])
            grind
        simp [missing]
      · simp only [List.length_cons, ih tail]
        omega

end MirageCore
