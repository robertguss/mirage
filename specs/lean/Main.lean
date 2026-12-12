import Lean.Data.Json
import MirageCore

open Lean Json
open MirageCore

partial def parseTy (j : Json) : Except String Ty := do
  let kind ← j.getObjValAs? String "kind"
  match kind with
  | "Int" => pure .int
  | "Bool" => pure .bool
  | "Str" => pure .str
  | "Budget" => pure .budget
  | "Option" => pure (.option (← parseTy (← j.getObjVal? "inner")))
  | "Result" => pure (.result (← parseTy (← j.getObjVal? "ok")) (← parseTy (← j.getObjVal? "err")))
  | "List" => pure (.list (← parseTy (← j.getObjVal? "elem")))
  | "Trusted" => pure (.trusted (← parseTy (← j.getObjVal? "inner")))
  | "Untrusted" => pure (.untrusted (← parseTy (← j.getObjVal? "inner")))
  | "Pii" => pure (.pii (← parseTy (← j.getObjVal? "inner")))
  | "Record" => pure (.record (← j.getObjValAs? String "name"))
  | "Enum" => pure (.enum (← j.getObjValAs? String "name"))
  | other => throw s!"unknown ty kind: {other}"

def parseUnOp (s : String) : Except String UnOp :=
  match s with
  | "neg" => pure .neg
  | "not" => pure .not
  | other => throw s!"unknown unop: {other}"

def parseBinOp (s : String) : Except String BinOp :=
  match s with
  | "add" => pure .add | "sub" => pure .sub | "mul" => pure .mul | "div" => pure .div | "mod" => pure .mod
  | "eq" => pure .eq | "ne" => pure .ne | "lt" => pure .lt | "le" => pure .le | "gt" => pure .gt | "ge" => pure .ge
  | "and" => pure .and | "or" => pure .or
  | other => throw s!"unknown binop: {other}"

def parseBuiltinOp (s : String) : Except String BuiltinOp :=
  match s with
  | "str_len" => pure .strLen | "str_eq" => pure .strEq | "str_concat" => pure .strConcat
  | "str_contains" => pure .strContains | "str_starts_with" => pure .strStartsWith | "str_ends_with" => pure .strEndsWith
  | "int_min" => pure .intMin | "int_max" => pure .intMax | "int_clamp" => pure .intClamp
  | "option_is_some" => pure .optionIsSome | "option_unwrap_or" => pure .optionUnwrapOr
  | "list_empty" => pure .listEmpty | "list_len" => pure .listLen | "list_get" => pure .listGet
  | "list_get_opt" => pure .listGetOpt | "list_push" => pure .listPush | "list_contains" => pure .listContains
  | "trust_literal" => pure .trustLiteral | "unwrap_trusted" => pure .unwrapTrusted
  | "untrusted_len" => pure .untrustedLen | "sanitize_alnum" => pure .sanitizeAlnum
  | "sanitize_int_range" => pure .sanitizeIntRange
  | "redact_pii" => pure .redactPii | "pii_wrap" => pure .piiWrap | "pii_len" => pure .piiLen | "pii_eq" => pure .piiEq
  | "budget_remaining" => pure .budgetRemaining | "budget_spend" => pure .budgetSpend | "budget_close" => pure .budgetClose
  | other => throw s!"unknown builtin: {other}"

def parsePat (j : Json) : Except String MatchPat := do
  let kind ← j.getObjValAs? String "kind"
  match kind with
  | "enum" => pure (.enumVariant (← j.getObjValAs? String "enum") (← j.getObjValAs? String "variant"))
  | "ok" => pure (.ok (← j.getObjValAs? String "binder"))
  | "err" => pure (.err (← j.getObjValAs? String "binder"))
  | "some" => pure (.some (← j.getObjValAs? String "binder"))
  | "none" => pure .none
  | other => throw s!"unknown pat: {other}"

partial def parseExpr (j : Json) : Except String Expr := do
  let kind ← j.getObjValAs? String "kind"
  match kind with
  | "int" => pure (.intLit (← j.getObjValAs? Int "v"))
  | "bool" => pure (.boolLit (← j.getObjValAs? Bool "v"))
  | "str" => pure (.strLit (← j.getObjValAs? String "v"))
  | "var" => pure (.var (← j.getObjValAs? String "name"))
  | "unary" => pure (.unary (← parseUnOp (← j.getObjValAs? String "op")) (← parseExpr (← j.getObjVal? "expr")))
  | "binary" => pure (.binary (← parseBinOp (← j.getObjValAs? String "op")) (← parseExpr (← j.getObjVal? "l")) (← parseExpr (← j.getObjVal? "r")))
  | "let" =>
    let ann ← match j.getObjVal? "ann" with
      | .ok .null => pure none
      | .ok a => pure (some (← parseTy a))
      | .error _ => pure none
    pure (.letE (← j.getObjValAs? String "name") ann (← parseExpr (← j.getObjVal? "val")) (← parseExpr (← j.getObjVal? "body")))
  | "if" => pure (.ifE (← parseExpr (← j.getObjVal? "cond")) (← parseExpr (← j.getObjVal? "then")) (← parseExpr (← j.getObjVal? "else")))
  | "guard" => pure (desugarGuard (← parseExpr (← j.getObjVal? "cond")) (← parseExpr (← j.getObjVal? "alt")) (← parseExpr (← j.getObjVal? "rest")))
  | "match" =>
    let scr ← parseExpr (← j.getObjVal? "scrutinee")
    let arr ← (← j.getObjVal? "arms").getArr?
    let mut arms : List (MatchPat × Expr) := []
    for item in arr do
      arms := arms ++ [(← parsePat (← item.getObjVal? "pat"), ← parseExpr (← item.getObjVal? "body"))]
    pure (.matchE scr arms)
  | "for" =>
    pure (.forFold (← j.getObjValAs? String "idx") (← parseExpr (← j.getObjVal? "lo"))
      (← parseExpr (← j.getObjVal? "hi")) (← j.getObjValAs? Int "fuel")
      (← j.getObjValAs? String "acc") (← parseExpr (← j.getObjVal? "init")) (← parseExpr (← j.getObjVal? "step")))
  | "record" =>
    let rname ← j.getObjValAs? String "name"
    let arr ← (← j.getObjVal? "fields").getArr?
    let mut fs : List (String × Expr) := []
    for item in arr do
      fs := fs ++ [(← item.getObjValAs? String "k", ← parseExpr (← item.getObjVal? "v"))]
    pure (.recordLit rname fs)
  | "spread" =>
    let rname ← j.getObjValAs? String "name"
    let base ← parseExpr (← j.getObjVal? "base")
    let arr ← (← j.getObjVal? "fields").getArr?
    let mut fs : List (String × Expr) := []
    for item in arr do
      fs := fs ++ [(← item.getObjValAs? String "k", ← parseExpr (← item.getObjVal? "v"))]
    pure (.recordSpread rname base fs)
  | "field" => pure (.fieldAccess (← parseExpr (← j.getObjVal? "base")) (← j.getObjValAs? String "field"))
  | "enum" => pure (.enumLit (← j.getObjValAs? String "enum") (← j.getObjValAs? String "variant"))
  | "ok" => pure (.resultOk (← parseExpr (← j.getObjVal? "expr")))
  | "err" => pure (.resultErr (← parseExpr (← j.getObjVal? "expr")))
  | "some" => pure (.optionSome (← parseExpr (← j.getObjVal? "expr")))
  | "none" => pure .optionNone
  | "builtin" =>
    let op ← parseBuiltinOp (← j.getObjValAs? String "op")
    let arr ← (← j.getObjVal? "args").getArr?
    let mut args : List Expr := []
    for a in arr do args := args ++ [← parseExpr a]
    pure (.builtin op args)
  | other => throw s!"unknown expr kind: {other}"

/-- The input transport tags values. The declared type determines the decoded
    record name, field order and nested field types, just as in the Rust oracle. -/
partial def parseVal (schema : Schema) (ty : Ty) (j : Json) : Except String Val := do
  let kind ← j.getObjValAs? String "kind"
  match ty, kind with
  | .trusted t, _ | .untrusted t, _ | .pii t, _ => parseVal schema t j
  | .int, "int" | .int, "budget" => pure (.int (← j.getObjValAs? Int "v"))
  | .budget, "budget" | .budget, "int" => pure (.budget (← j.getObjValAs? Int "v"))
  | .bool, "bool" => pure (.bool (← j.getObjValAs? Bool "v"))
  | .str, "str" => pure (.str (← j.getObjValAs? String "v"))
  | .list t, "list" =>
    let arr ← (← j.getObjVal? "items").getArr?
    pure (.list (← arr.toList.mapM (parseVal schema t)))
  | .record name, "record" =>
    let some decl := schema.findRecord name | throw s!"unknown record {name}"
    let mut supplied := Json.mkObj []
    for field in ← (← j.getObjVal? "fields").getArr? do
      supplied := supplied.setObjVal! (← field.getObjValAs? String "k") (← field.getObjVal? "v")
    let fields ← decl.fields.mapM fun (key, fieldTy) => do
      pure (key, ← parseVal schema fieldTy (← supplied.getObjVal? key))
    pure (.record name fields)
  | .enum name, "enum" => pure (.enum name (← j.getObjValAs? String "variant"))
  | .option t, "some" => pure (.optionSome (← parseVal schema t (← j.getObjVal? "v")))
  | .option _, "none" => pure .optionNone
  | .result t _, "ok" => pure (.resultOk (← parseVal schema t (← j.getObjVal? "v")))
  | .result _ t, "err" => pure (.resultErr (← parseVal schema t (← j.getObjVal? "v")))
  | _, _ => throw s!"unexpected value kind {kind}"

partial def valToJson : Val → Json
  | .int n | .budget n => Json.num n
  | .bool b => Json.bool b
  | .str s => Json.str s
  | .list xs => Json.arr (xs.map valToJson).toArray
  | .record _ fs => Json.mkObj (fs.map (fun p => (p.1, valToJson p.2)))
  | .enum _ var => Json.str var
  | .optionSome v => Json.mkObj [("some", valToJson v)]
  | .optionNone => Json.null
  | .resultOk v => Json.mkObj [("ok", valToJson v)]
  | .resultErr v => Json.mkObj [("err", valToJson v)]

def parseSchema (j : Json) : Except String Schema := do
  let recsArr ← match j.getObjVal? "records" with | .ok v => v.getArr? | .error _ => pure #[]
  let mut recs : List RecordDef := []
  for rj in recsArr do
    let rname ← rj.getObjValAs? String "name"
    let farr ← (← rj.getObjVal? "fields").getArr?
    let mut fs : List (String × Ty) := []
    for fj in farr do
      fs := fs ++ [(← fj.getObjValAs? String "k", ← parseTy (← fj.getObjVal? "ty"))]
    recs := recs ++ [{ name := rname, fields := fs }]
  let enumsArr ← match j.getObjVal? "enums" with | .ok v => v.getArr? | .error _ => pure #[]
  let mut enums : List EnumDef := []
  for ej in enumsArr do
    let ename ← ej.getObjValAs? String "name"
    let varr ← (← ej.getObjVal? "variants").getArr?
    let mut vs : List String := []
    for vj in varr do vs := vs ++ [← vj.getStr?]
    enums := enums ++ [{ name := ename, variants := vs }]
  pure { records := recs, enums := enums }

def runCase (j : Json) : Json :=
  match (do
    let schema ← match j.getObjVal? "schema" with | .ok sj => parseSchema sj | .error _ => pure {}
    let name ← j.getObjValAs? String "name"
    let parr ← (← j.getObjVal? "params").getArr?
    let mut params : List (String × Ty) := []
    for pj in parr do
      params := params ++ [(← pj.getObjValAs? String "name", ← parseTy (← pj.getObjVal? "ty"))]
    let retTy ← parseTy (← j.getObjVal? "return_ty")
    let body ← parseExpr (← j.getObjVal? "body")
    let argsArr ← match j.getObjVal? "args" with | .ok aj => aj.getArr? | .error _ => pure #[]
    pure (schema, ({ name, params, returnTy := retTy, body } : Brick), argsArr.toList)) with
  | .error msg => Json.mkObj [("ok", Json.bool false), ("stage", Json.str "parse"), ("error", Json.str msg)]
  | .ok (schema, brick, rawArgs) =>
    match checkBrick schema brick with
    | .error code =>
      Json.mkObj [("ok", Json.bool false), ("stage", Json.str "check"), ("code", Json.str code.toString)]
    | .ok ir =>
      let args := (brick.params.zip rawArgs).mapM fun ((_, ty), j) => parseVal schema ty j
      let failure := fun code => Json.mkObj [("ok", .bool false), ("stage", .str "eval"), ("code", .str code)]
      match args with
      | .error _ => failure "E002_JSON_DECODE"
      | .ok vs =>
        if vs.length != brick.params.length then failure "T011_ARITY"
        else match evalBrick ir vs with
          | .error code => failure code.toString
          | .ok val => Json.mkObj [("ok", Json.bool true), ("value", valToJson val)]

def main : IO UInt32 := do
  let stdin ← IO.getStdin
  let raw ← stdin.readToEnd
  match Json.parse raw with
  | .error e =>
    IO.eprintln s!"json parse error: {e}"
    return 1
  | .ok j =>
    match j.getArr? with
    | .error e =>
      IO.eprintln s!"expected array of cases: {e}"
      return 1
    | .ok items =>
      let results := items.map runCase
      IO.println (Json.arr results).compress
      return 0
