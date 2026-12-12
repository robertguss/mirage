import Lean.Data.Json
import MirageCore.Calls

open Lean MirageCore MirageCore.Calls

def scalar : Json → Except String Val
  | .bool b => pure (.bool b)
  | .str s => pure (.str s)
  | j => .int <$> fromJson? j

def operator : String → Except String BinOp
  | "+" => pure .add | "-" => pure .sub | "*" => pure .mul
  | "/" => pure .div | "%" => pure .mod
  | "==" => pure .eq | "!=" => pure .ne
  | "<" => pure .lt | "<=" => pure .le | ">" => pure .gt | ">=" => pure .ge
  | "&&" => pure .and | "||" => pure .or
  | op => throw s!"unsupported binary operator {op}"

partial def parseTerm (j : Json) : Except String Calls.Term := do
  match (← j.getArr?).toList with
  | [.str "lit", v] => pure (.lit (← scalar v))
  | [.str "var", i] => pure (.var (← fromJson? i))
  | [.str "bin", .str op, l, r] => pure (.binary (← operator op) (← parseTerm l) (← parseTerm r))
  | [.str "let", v, b] => pure (.letE (← parseTerm v) (← parseTerm b))
  | [.str "if", c, t, f] => pure (.ifE (← parseTerm c) (← parseTerm t) (← parseTerm f))
  | [.str "call", .str h, .arr args] => pure (.call h (← args.toList.mapM parseTerm))
  | [.str "fold", lo, hi, cap, init, step] =>
    pure (.fold (← parseTerm lo) (← parseTerm hi) (← fromJson? cap) (← parseTerm init) (← parseTerm step))
  | _ => throw s!"unsupported term {j}"

def parseBrick (j : Json) : Except String (String × Definition) := do
  let hash ← j.getObjValAs? String "hash"
  let arity ← j.getObjValAs? Nat "arity"
  let pre ← (← (← j.getObjVal? "pre").getArr?).toList.mapM parseTerm
  let body ← parseTerm (← j.getObjVal? "body")
  let post ← (← (← j.getObjVal? "post").getArr?).toList.mapM parseTerm
  pure (hash, ⟨arity, pre, body, post⟩)

def outcome : Except String Val → Except String Json
  | .ok (.int v) => pure (.mkObj [("value", toJson v)])
  | .ok (.bool v) => pure (.mkObj [("value", toJson v)])
  | .ok (.str v) => pure (.mkObj [("value", toJson v)])
  | .ok _ => throw "unsupported call result"
  | .error "MODEL_DEPTH" => throw "Lean call model depth exhausted"
  | .error e => pure (.mkObj [("error", toJson e)])

def checkCalls (data : Json) : Except String Nat := do
  let mut count := 0
  for group in ← data.getArr? do
    let name ← group.getObjValAs? String "name"
    let table ← (← (← group.getObjVal? "bricks").getArr?).toList.mapM parseBrick
    let hash ← group.getObjValAs? String "entry"
    let some entry := table.lookup hash | throw s!"missing entry in {name}"
    for test in ← (← group.getObjVal? "runs").getArr? do
      let args ← (← (← test.getObjVal? "args").getArr?).toList.mapM scalar
      let obs := invoke (Calls.eval table 128) entry args
      let actual ← outcome obs.result
      let (fuel, success) := CallFuel.run obs.trace 0
      unless actual == (← test.getObjVal? "outcome") && fuel == (← test.getObjValAs? Nat "fuel") &&
          success == succeeded obs.result do
        throw s!"{name} mismatch, Rust {test.compress}, Lean {actual.compress} fuel {fuel}"
      count := count + 1
  if count == 0 then throw "empty call corpus"
  pure count

def main (args : List String) : IO Unit := do
  let [path] := args | throw (IO.userError "expected a call corpus file")
  match Json.parse (← IO.FS.readFile path) >>= checkCalls with
  | .error e => throw (IO.userError e)
  | .ok count => IO.println s!"[lean] {count} Rust/Lean call outcomes and fuel totals matched"
