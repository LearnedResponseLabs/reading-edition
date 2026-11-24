import Toy.Defs

theorem double_even_core (n : Nat) : 2 ∣ double n := ⟨n, rfl⟩

theorem double_even (n : Nat) : 2 ∣ double n := by
  exact double_even_core n
