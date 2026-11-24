import Toy.Defs

/-! Frozen statements of the toy paper: the defining equation, then the theorem. -/

example (n : Nat) : double n = 2 * n := rfl

theorem double_even (n : Nat) : 2 ∣ double n := by
  sorry
