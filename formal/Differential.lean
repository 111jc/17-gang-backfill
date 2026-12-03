import Gang
open Gang

def main : IO Unit := do
  for occupied in [:16] do
    let own : Owner := fun i => if occupied.testBit i then some 1 else none
    for pick in [:16] do
      let ids := (List.range 4).filter (fun i => pick.testBit i)
      for d in [:2] do
        for w in [1:4] do
          let ok := grantOK own 4 2 d w ids
          IO.println s!"ledger,{occupied},{pick},{d},{w},{if ok then 1 else 0}"
  for t in [:3] do
    for p in [1:5] do
      for r in [:3] do
        for c in [:3] do
          for d in [:12] do
            for old in [false,true] do
              let ok := gate t p r c d old
              IO.println s!"gate,{t},{p},{r},{c},{d},{if old then 1 else 0},{if ok then 1 else 0}"
