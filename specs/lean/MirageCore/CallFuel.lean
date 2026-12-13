namespace MirageCore.CallFuel

/-- A finite trace of metered body work. A rejected call can fail with zero body cost. -/
inductive Trace where
  | work (cost : Nat) (success : Bool)
  | seq (first rest : Trace)
  | call (child : Trace)

def maxFuel : Nat := 2 ^ 64 - 1

/-- Flatten calls and count only executed work in unbounded arithmetic. -/
def exact : Trace → Nat × Bool
  | .work cost ok => (cost, ok)
  | .seq first rest =>
    let (used, ok) := exact first
    if ok then
      let (more, done) := exact rest
      (used + more, done)
    else (used, false)
  | .call child => exact child

/-- Each call starts a fresh meter. Even failed children return their charges. -/
def run : Trace → Nat → Nat × Bool
  | .work cost ok, initial => (min maxFuel (initial + cost), ok)
  | .seq first rest, initial =>
    let (used, ok) := run first initial
    if ok then run rest used else (used, false)
  | .call child, initial =>
    let (used, ok) := run child 0
    (min maxFuel (initial + used), ok)

theorem run_eq_exact (trace : Trace) (initial : Nat) :
    run trace initial = (min maxFuel (initial + (exact trace).1), (exact trace).2) := by
  induction trace generalizing initial with
  | work => rfl
  | seq first rest ih₁ ih₂ =>
    cases h : exact first with
    | mk used ok =>
      cases ok
      · simp [run, exact, ih₁, h]
      · cases k : exact rest with
        | mk more done =>
          simp [run, exact, ih₁, ih₂, h, k]
          omega
  | call child ih =>
    simp [run, exact, ih]
    omega

end MirageCore.CallFuel
