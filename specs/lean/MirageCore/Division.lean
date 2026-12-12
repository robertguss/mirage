import MirageCore.Eval

namespace MirageCore

private theorem checked_machine_int (n : Int64) : checkedI64 n.toInt = .ok n.toInt := by
  have h := n.le_toInt
  have k := n.toInt_lt
  have fits : inI64 n.toInt = true := by
    simp only [inI64, I64_MIN, I64_MAX, Bool.and_eq_true]
    exact ⟨decide_eq_true h, decide_eq_true (by omega)⟩
  simp [checkedI64, fits]

theorem checked_div_rem_zero (a : Int) :
    checkedDivI64 a 0 = .error .E006_DIV_ZERO ∧
    checkedRemI64 a 0 = .error .E006_DIV_ZERO := by
  simp [checkedDivI64, checkedRemI64]

theorem checked_div_rem_overflow :
    checkedDivI64 I64_MIN (-1) = .error .E003_OVERFLOW ∧
    checkedRemI64 I64_MIN (-1) = .error .E003_OVERFLOW := by
  simp [checkedDivI64, checkedRemI64]

private theorem machine_tdiv (a b : Int64) (safe : ¬(a.toInt = I64_MIN ∧ b.toInt = -1)) :
    (a / b).toInt = a.toInt.tdiv b.toInt := by
  by_cases h : a = Int64.minValue
  · apply Int64.toInt_div_of_ne_right
    intro k
    exact safe ⟨by rw [h]; rfl, by rw [k]; rfl⟩
  · exact Int64.toInt_div_of_ne_left a b h

theorem checked_div_rem_int64 (a b : Int64) (nz : b.toInt ≠ 0)
    (safe : ¬(a.toInt = I64_MIN ∧ b.toInt = -1)) :
    checkedDivI64 a.toInt b.toInt = .ok (a / b).toInt ∧
    checkedRemI64 a.toInt b.toInt = .ok (a % b).toInt := by
  have div := machine_tdiv a b safe
  simp only [checkedDivI64, checkedRemI64, beq_iff_eq, Bool.and_eq_true, nz, safe, ite_false]
  rw [← div, ← Int64.toInt_mod]
  exact ⟨checked_machine_int _, checked_machine_int _⟩

theorem checked_div_rem_spec (a b : Int64) (nz : b.toInt ≠ 0)
    (safe : ¬(a.toInt = I64_MIN ∧ b.toInt = -1)) (q r : Int) :
    (checkedDivI64 a.toInt b.toInt = .ok q ∧ checkedRemI64 a.toInt b.toInt = .ok r) ↔
      r + b.toInt * q = a.toInt ∧
      (if 0 ≤ a.toInt then 0 ≤ r ∧ r < (b.toInt.natAbs : Int)
       else -(b.toInt.natAbs : Int) < r ∧ r ≤ 0) := by
  obtain ⟨hd, hr⟩ := checked_div_rem_int64 a b nz safe
  rw [hd, hr, Except.ok.injEq, Except.ok.injEq, Int64.toInt_mod]
  have div := machine_tdiv a b safe
  rw [div]
  split
  · exact Int.tdiv_tmod_unique (by assumption) nz
  · exact Int.tdiv_tmod_unique' (by omega) nz

def smtQuotient (a b : Int) : Int :=
  let magnitude : Int := ↑(a.natAbs / b.natAbs)
  if (a < 0) ↔ (b < 0) then magnitude else -magnitude

theorem smt_quotient_eq_tdiv (a b : Int) : smtQuotient a b = a.tdiv b := by
  unfold smtQuotient
  rw [Int.ofNat_tdiv]
  by_cases ha : a < 0
  · have ea : (a.natAbs : Int) = -a := by
      rw [← Int.natAbs_neg, Int.natAbs_of_nonneg (by omega)]
    by_cases hb : b < 0
    · have eb : (b.natAbs : Int) = -b := by
        rw [← Int.natAbs_neg, Int.natAbs_of_nonneg (by omega)]
      simp [ha, hb, ea, eb, Int.neg_tdiv]
    · simp [ha, hb, ea, Int.natAbs_of_nonneg (show 0 ≤ b by omega), Int.neg_tdiv]
  · have ea := Int.natAbs_of_nonneg (show 0 ≤ a by omega)
    by_cases hb : b < 0
    · have eb : (b.natAbs : Int) = -b := by
        rw [← Int.natAbs_neg, Int.natAbs_of_nonneg (by omega)]
      simp [ha, hb, ea, eb]
    · simp [ha, hb, ea, Int.natAbs_of_nonneg (show 0 ≤ b by omega)]

theorem checked_div_rem_smt (a b : Int64) (nz : b.toInt ≠ 0)
    (safe : ¬(a.toInt = I64_MIN ∧ b.toInt = -1)) :
    let q := smtQuotient a.toInt b.toInt
    checkedDivI64 a.toInt b.toInt = .ok q ∧
    checkedRemI64 a.toInt b.toInt = .ok (a.toInt - b.toInt * q) := by
  obtain ⟨hd, hr⟩ := checked_div_rem_int64 a b nz safe
  dsimp only
  rw [hd, hr, machine_tdiv a b safe, Int64.toInt_mod, smt_quotient_eq_tdiv]
  have h := Int.tmod_add_mul_tdiv a.toInt b.toInt
  exact ⟨rfl, congrArg Except.ok (by omega)⟩

end MirageCore
