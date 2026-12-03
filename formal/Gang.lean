import Std

namespace Gang

abbrev Owner := Nat → Option Nat

def grantOK (own : Owner) (capacity domainSize domain width : Nat) (ids : List Nat) : Bool :=
  decide (0 < width) && decide (0 < domainSize) && decide ids.Nodup &&
  decide (ids.length = width) &&
  ids.all (fun i => decide (i < capacity ∧ i / domainSize = domain ∧ own i = none))

def grant (own : Owner) (capacity domainSize domain width job : Nat) (ids : List Nat) : Owner :=
  if grantOK own capacity domainSize domain width ids then
    fun i => if i ∈ ids then some job else own i
  else own

theorem rejected (o : Owner) (c s d w j : Nat) (ids : List Nat)
    (h : grantOK o c s d w ids = false) : grant o c s d w j ids = o := by
  simp [grant, h]

theorem wholeGang (o : Owner) (c s d w j : Nat) (ids : List Nat)
    (h : grantOK o c s d w ids = true) :
    ids.Nodup ∧ ids.length = w ∧
      ∀ i ∈ ids, i < c ∧ i / s = d ∧ o i = none ∧ grant o c s d w j ids i = some j := by
  simp only [grantOK, Bool.and_eq_true, decide_eq_true_eq, List.all_eq_true] at h
  obtain ⟨⟨⟨⟨hp, hs⟩, hn⟩, hw⟩, hall⟩ := h
  refine ⟨hn, hw, ?_⟩
  intro i hi
  obtain ⟨hc, hd, hfree⟩ := hall i hi
  have yes : grantOK o c s d w ids = true := by
    simp only [grantOK, Bool.and_eq_true, decide_eq_true_eq, List.all_eq_true]
    exact ⟨⟨⟨⟨hp, hs⟩, hn⟩, hw⟩, hall⟩
  exact ⟨hc, hd, hfree, by simp [grant, yes, hi]⟩

theorem untouched (o : Owner) (c s d w j i : Nat) (ids : List Nat) (h : i ∉ ids) :
    grant o c s d w j ids i = o i := by
  by_cases ok : grantOK o c s d w ids = true <;> simp [grant, ok, h]

theorem currentOwnerPreserved (o : Owner) (c s d w j i old : Nat) (ids : List Nat)
    (h : o i = some old) : grant o c s d w j ids i = some old := by
  by_cases ok : grantOK o c s d w ids = true
  · by_cases mem : i ∈ ids
    · have hf := (wholeGang o c s d w j ids ok).2.2 i mem
      simp [h] at hf
    · rw [untouched o c s d w j i ids mem, h]
  · simp [grant, ok, h]

theorem outsideRemainsEmpty (o : Owner) (c s d w j i : Nat) (ids : List Nat)
    (prior : ∀ k, c ≤ k → o k = none) (outside : c ≤ i) :
    grant o c s d w j ids i = none := by
  by_cases ok : grantOK o c s d w ids = true
  · by_cases mem : i ∈ ids
    · have lim := ((wholeGang o c s d w j ids ok).2.2 i mem).1
      omega
    · rw [untouched o c s d w j i ids mem, prior i outside]
  · simp [grant, ok, prior i outside]

theorem physicalQuota (o : Owner) (c : Nat) :
    ((List.range c).filter (fun i => (o i).isSome)).length ≤ c := by
  simpa using List.length_filter_le (fun i => (o i).isSome) (List.range c)

def gate (t predicted restore cost deadline : Nat) (old : Bool) : Bool :=
  decide (t + (if old then 2 else 1) * (restore + predicted) + cost ≤ deadline)

theorem predictedHandoff (t p actual rd wr deadline : Nat) (old : Bool)
    (ok : gate t p rd wr deadline old = true) (coverage : actual ≤ p) :
    t + rd + actual + wr ≤ deadline := by
  cases old <;> simp [gate] at ok <;> omega

theorem earliestFilter (arrival runtime finish horizon : Nat)
    (fastest : arrival + runtime ≤ finish) (onTime : finish ≤ horizon) :
    arrival + runtime ≤ horizon := Nat.le_trans fastest onTime

/-- A price q gives each selected job at most q-cost units of discount. -/
theorem discountCover (q : Nat) (costs : List Nat) :
    costs.length * q ≤ costs.sum + (costs.map (fun x => q-x)).sum := by
  induction costs with
  | nil => simp
  | cons x xs ih =>
    simp only [List.length_cons, Nat.succ_mul, List.sum_cons, List.map_cons]
    omega

theorem discountSublist {xs ys : List Nat} (q : Nat) (h : xs.Sublist ys) :
    (xs.map (fun x => q-x)).sum ≤ (ys.map (fun x => q-x)).sum := by
  induction h with
  | slnil => simp
  | cons a _ ih => simp only [List.map_cons, List.sum_cons]; omega
  | cons₂ a _ ih => simp only [List.map_cons, List.sum_cons]; omega

theorem capacityCertificate (all selected : List Nat) (cap k q : Nat)
    (subset : selected.Sublist all) (budget : selected.sum ≤ cap)
    (certificate : cap + (all.map (fun x => q-x)).sum < (k+1)*q) : selected.length ≤ k := by
  have paid := discountCover q selected
  have discounts := discountSublist q subset
  by_cases many : k+1 ≤ selected.length
  · have price := Nat.mul_le_mul_right q many
    omega
  · omega

end Gang

#print axioms Gang.rejected
#print axioms Gang.wholeGang
#print axioms Gang.untouched
#print axioms Gang.currentOwnerPreserved
#print axioms Gang.outsideRemainsEmpty
#print axioms Gang.physicalQuota
#print axioms Gang.predictedHandoff
#print axioms Gang.earliestFilter
#print axioms Gang.discountCover
#print axioms Gang.discountSublist
#print axioms Gang.capacityCertificate
