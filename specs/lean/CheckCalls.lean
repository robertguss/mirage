import Lean.Data.Json
import Std.Data.TreeMap
import MirageCore.Calls
import MirageCore.MapKeys
import MirageCore.BuiltinNames

open Lean MirageCore MirageCore.Calls

def parseBytes (j : Json) : Except String Val := do
  let items ← j.getObjValAs? (List Nat) "bytes"
  let bs ← items.mapM fun n => do
    unless n < 256 do throw s!"invalid byte {n}"
    pure n.toUInt8
  pure (.bytes bs)

def scalar : Json → Except String Val
  | .bool b => pure (.bool b)
  | .str s => pure (.str s)
  | j => .int <$> fromJson? j

def inputValue : Json → Except String Val
  | .arr xs => .list <$> xs.toList.mapM scalar
  | j@(.obj _) => do
    if (j.getObjVal? "bytes").isOk then parseBytes j
    else if let .ok m := j.getObjVal? "map" then do
      let kind : KeyKind := if (← j.getObjValAs? Bool "integerKeys") then .int else .str
      let entries ← (← m.getObj?).toList.mapM fun (k, v) => do pure (k, ← kind.decode k, ← scalar v)
      pure (.map entries)
    else .budget <$> j.getObjValAs? Int "budget"
  | j => scalar j

def operator : String → Except String BinOp
  | "+" => pure .add | "-" => pure .sub | "*" => pure .mul
  | "/" => pure .div | "%" => pure .mod
  | "==" => pure .eq | "!=" => pure .ne
  | "<" => pure .lt | "<=" => pure .le | ">" => pure .gt | ">=" => pure .ge
  | "&&" => pure .and | "||" => pure .or
  | op => throw s!"unsupported binary operator {op}"

partial def parseTerm (j : Json) : Except String Calls.Term := do
  match (← j.getArr?).toList with
  | [.str "lit", v@(.obj _)] => pure (.lit (← parseBytes v))
  | [.str "lit", v] => pure (.lit (← scalar v))
  | [.str "var", i] => pure (.var (← fromJson? i))
  | [.str "neg", e] => pure (.unary .neg (← parseTerm e))
  | [.str "not", e] => pure (.unary .not (← parseTerm e))
  | [.str "record", .str name, .arr fields] =>
    let parsed ← fields.toList.mapM fun field => do
      let [.str key, value] := (← field.getArr?).toList | throw s!"invalid field {field}"
      pure (key, ← parseTerm value)
    unless (parsed.map Prod.fst).Nodup do throw s!"duplicate field in {name}"
    pure (.recordLit name parsed)
  | [.str "field", base, .str name] => pure (.fieldAccess (← parseTerm base) name)
  | [.str "bin", .str op, l, r] => pure (.binary (← operator op) (← parseTerm l) (← parseTerm r))
  | [.str "let", v, b] => pure (.letE (← parseTerm v) (← parseTerm b))
  | [.str "if", c, t, f] => pure (.ifE (← parseTerm c) (← parseTerm t) (← parseTerm f))
  | [.str "enum", .str name, .str variant] => pure (.lit (.enum name variant))
  | [.str "none"] => pure .optionNone
  | [.str "some", e] => pure (.optionSome (← parseTerm e))
  | [.str "ok", e] => pure (.resultOk (← parseTerm e))
  | [.str "err", e] => pure (.resultErr (← parseTerm e))
  | [.str "match", scr, .arr arms] =>
    let parsed ← arms.toList.mapM fun arm => do
      let (pat, body) ← match (← arm.getArr?).toList with
        | [.str "enum", .str name, .str variant, b] => pure (IrPat.enumVariant name variant, b)
        | [.str "some", b] => pure (IrPat.some, b)
        | [.str "none", b] => pure (IrPat.none, b)
        | [.str "ok", b] => pure (IrPat.ok, b)
        | [.str "err", b] => pure (IrPat.err, b)
        | _ => throw s!"unsupported arm {arm}"
      pure (pat, ← parseTerm body)
    pure (.matchE (← parseTerm scr) parsed)
  | [.str "builtin", .str name, .arr args] =>
    pure (.builtin (← parseBuiltinOp name) (← args.toList.mapM parseTerm))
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

mutual
  def callValue : Val → Except String Json
    | .int v => pure (toJson v)
    | .bytes bs => pure (.mkObj [("bytes", toJson (bs.map UInt8.toNat))])
    | .budget v => pure (.mkObj [("budget", toJson v)])
    | .list xs => do pure (.arr (← callItems xs).toArray)
    | .bool v => pure (toJson v)
    | .str v => pure (toJson v)
    | .enum _ v => pure (toJson v)
    | .map entries => do pure (.mkObj [("map", .mkObj (← callMap entries))])
    | .record name fields => do
      let values ← callFields fields
      pure (.mkObj [("record", toJson name), ("fields", .mkObj values)])
    | .optionNone => pure .null
    | .optionSome v => do pure (.mkObj [("some", ← callValue v)])
    | .resultOk v => do pure (.mkObj [("ok", ← callValue v)])
    | .resultErr v => do pure (.mkObj [("err", ← callValue v)])

  def callItems : List Val → Except String (List Json)
    | [] => pure []
    | v :: rest => do pure ((← callValue v) :: (← callItems rest))

  def callMap : List (String × MapKey × Val) → Except String (List (String × Json))
    | [] => pure []
    | (key, _, value) :: rest => do pure ((key, ← callValue value) :: (← callMap rest))

  def callFields : List (String × Val) → Except String (List (String × Json))
    | [] => pure []
    | (key, value) :: rest => do pure ((key, ← callValue value) :: (← callFields rest))
end

def outcome : Except String Val → Except String Json
  | .ok v => do pure (.mkObj [("value", ← callValue v)])
  | .error "MODEL_DEPTH" => throw "Lean call model depth exhausted"
  | .error e => pure (.mkObj [("error", toJson e)])

def resultShape : Val → String
  | .int _ => "Int"
  | .bytes _ => "Bytes"
  | .budget _ => "Budget"
  | .list _ => "List"
  | .map _ => "Map"
  | .bool _ => "Bool"
  | .str _ => "Str"
  | .enum name _ => name
  | .record name _ => s!"Record({name})"
  | .optionNone => "None"
  | .optionSome v => s!"Some({resultShape v})"
  | .resultOk v => s!"Ok({resultShape v})"
  | .resultErr v => s!"Err({resultShape v})"

/-- Count only operators that a successful entry must have evaluated. Do not
    infer coverage from a definition, an unselected arm or a failed argument. -/
def strictBuiltins : Calls.Term → List BuiltinOp
  | .builtin op xs => op :: xs.flatMap strictBuiltins
  | .letE x body => strictBuiltins x ++ strictBuiltins body
  | .recordLit _ fields => fields.flatMap fun f => strictBuiltins f.2
  | _ => []
decreasing_by
  all_goals simp_wf
  all_goals try have lt := List.sizeOf_lt_of_mem (by assumption : _ ∈ _)
  all_goals first | omega | (cases f; simp_all; omega)

def checkCalls (data : Json) : Except String (Nat × Json) := do
  let rust ← data.getObjValAs? (List String) "builtins"
  let lean := builtinNames.map Prod.fst
  unless rust.mergeSort (· ≤ ·) == lean.mergeSort (· ≤ ·) do
    throw s!"builtin name mismatch, Rust {rust}, Lean {lean}"
  let mut count := 0
  let mut seen : List BuiltinOp := []
  let mut outcomes : Std.TreeMap String Nat := {}
  for group in ← (← data.getObjVal? "groups").getArr? do
    let name ← group.getObjValAs? String "name"
    let table ← (← (← group.getObjVal? "bricks").getArr?).toList.mapM parseBrick
    let hash ← group.getObjValAs? String "entry"
    let some entry := table.lookup hash | throw s!"missing entry in {name}"
    let mut passed := false
    for test in ← (← group.getObjVal? "runs").getArr? do
      let args ← (← (← test.getObjVal? "args").getArr?).toList.mapM inputValue
      let obs := invoke (Calls.eval table 128) entry args
      let actual ← outcome obs.result
      let (fuel, success) := CallFuel.run obs.trace 0
      unless actual == (← test.getObjVal? "outcome") && fuel == (← test.getObjValAs? Nat "fuel") &&
          success == succeeded obs.result do
        throw s!"{name} mismatch, Rust {test.compress}, Lean {actual.compress} fuel {fuel}"
      let label := match obs.result with
        | .ok v => resultShape v
        | .error code => code
      outcomes := outcomes.insert label (outcomes.getD label 0 + 1)
      passed := passed || success
      count := count + 1
    if passed then seen := strictBuiltins entry.body ++ seen
  if count == 0 then throw "empty call corpus"
  let missing := builtinNames.filter fun (_, op) => !seen.contains op
  unless missing.isEmpty do throw s!"missing successful builtin cases: {missing.map Prod.fst}"
  pure (count, .mkObj (outcomes.toList.map fun (key, n) => (key, toJson n)))

def main (args : List String) : IO Unit := do
  let [path] := args | throw (IO.userError "expected a call corpus file")
  match Json.parse (← IO.FS.readFile path) >>= checkCalls with
  | .error e => throw (IO.userError e)
  | .ok (count, outcomes) =>
    IO.println s!"[lean] {count} Rust/Lean call outcomes and fuel totals matched"
    IO.println s!"[lean] exercised {builtinNames.length} builtins in successful entries"
    IO.println s!"CALL_OUTCOMES {outcomes.compress}"
