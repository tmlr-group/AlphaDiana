import Lean

namespace LatestAttempt

structure Attempt where
  key : Nat
  ordinal : Nat
  deriving Lean.FromJson, Lean.ToJson

def latest (key : Nat) : List Attempt → Option Attempt
  | [] => none
  | row :: rest =>
    match latest key rest with
    | some matchRow => some matchRow
    | none => if row.key == key then some row else none

def firstKeys : List Nat → List Nat
  | [] => []
  | key :: rest => key :: (firstKeys rest).filter (· != key)

def select (rows : List Attempt) : List (Nat × Option Attempt) :=
  (firstKeys (rows.map Attempt.key)).map (fun key => (key, latest key rows))

/-- The reference selects the last occurrence in the persisted input order. -/
theorem latest_is_last_matching (key : Nat) (rows : List Attempt) :
    latest key rows = (rows.filter (fun row => row.key == key)).getLast? := by
  induction rows with
  | nil => rfl
  | cons row rest ih =>
    rw [latest, ih, List.filter_cons]
    cases h : row.key == key
    · simp only [Bool.false_eq_true, if_false]
      cases (rest.filter (fun item => item.key == key)).getLast? <;> rfl
    · simp only [if_true, List.getLast?_cons]
      cases (rest.filter (fun item => item.key == key)).getLast? <;> rfl

/-- The key list contains every input key and contains each key once. -/
theorem mem_firstKeys (key : Nat) (keys : List Nat) :
    key ∈ firstKeys keys ↔ key ∈ keys := by
  induction keys with
  | nil => rfl
  | cons head rest ih =>
    by_cases h : key = head
    · simp [firstKeys, h]
    · simp [firstKeys, h, ih]

theorem firstKeys_nodup (keys : List Nat) : (firstKeys keys).Nodup := by
  induction keys with
  | nil => exact List.nodup_nil
  | cons key rest ih =>
    apply List.nodup_cons.mpr
    exact ⟨by simp, ih.filter _⟩

/-- Later attempts replace values without moving the first-seen key. -/
theorem select_keys (rows : List Attempt) :
    (select rows).map Prod.fst = firstKeys (rows.map Attempt.key) := by
  simp [select, List.map_map, Function.comp_def]

#print axioms latest_is_last_matching
#print axioms mem_firstKeys
#print axioms firstKeys_nodup
#print axioms select_keys

end LatestAttempt

def main : IO Unit := do
  let input ← (← IO.getStdin).getLine
  let cases : List (List LatestAttempt.Attempt) ←
    IO.ofExcept (Lean.Json.parse input >>= Lean.fromJson?)
  let selections := cases.map LatestAttempt.select
  (← IO.getStdout).putStrLn (Lean.toJson selections).compress
