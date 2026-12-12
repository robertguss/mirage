import MirageCore.Eval

namespace MirageCore

theorem bytes_len (bs : List UInt8) :
    evalBuiltin .bytesLen [.bytes bs] = .ok (.int bs.length) := rfl

theorem bytes_eq (xs ys : List UInt8) :
    evalBuiltin .bytesEq [.bytes xs, .bytes ys] = .ok (.bool true) ↔ xs = ys := by
  simp [evalBuiltin]

theorem bytes_get_bounds (bs : List UInt8) (i : Int) :
    evalBuiltin .bytesGet [.bytes bs, .int i] = .error .E009_BOUNDS ↔
      i < 0 ∨ (bs.length : Int) ≤ i := by
  by_cases neg : i < 0
  · simp [evalBuiltin, neg]
  by_cases h : i.toNat < bs.length
  · rw [evalBuiltin, ite_eq_right neg, List.getElem?_eq_getElem h]
    constructor
    · intro impossible; contradiction
    · intro bad; omega
  · rw [evalBuiltin, ite_eq_right neg, List.getElem?_eq_none (by omega)]
    exact iff_of_true rfl (by omega)

/-- Valid indexing returns the exact unsigned octet, including values above 127. -/
theorem bytes_get_value (bs : List UInt8) (i : Int) (lo : 0 ≤ i) (hi : i < bs.length) :
    evalBuiltin .bytesGet [.bytes bs, .int i] =
      .ok (.int (bs[i.toNat]'(by omega)).toNat) := by
  rw [evalBuiltin, ite_eq_right (by omega), List.getElem?_eq_getElem (by omega)]

theorem bytes_get_range (bs : List UInt8) (i : Int) (n : Int)
    (ok : evalBuiltin .bytesGet [.bytes bs, .int i] = .ok (.int n)) :
    0 ≤ n ∧ n ≤ 255 := by
  have bounds : ¬ (i < 0 ∨ (bs.length : Int) ≤ i) := by
    intro bad
    rw [(bytes_get_bounds bs i).mpr bad] at ok
    contradiction
  rw [bytes_get_value bs i (by omega) (by omega)] at ok
  cases ok
  have := (bs[i.toNat]'(by omega)).toNat_lt
  omega

end MirageCore
