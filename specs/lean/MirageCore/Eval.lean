import MirageCore.Syntax
import MirageCore.Checker
import MirageCore.MapOps

namespace MirageCore

def I64_MIN : Int := -(2 ^ 63 : Int)
def I64_MAX : Int := (2 ^ 63 : Int) - 1

def inI64 (n : Int) : Bool :=
  I64_MIN ≤ n && n ≤ I64_MAX

def checkedI64 (n : Int) : Except ErrCode Int :=
  if inI64 n then .ok n else .error .E003_OVERFLOW

/-- Rust truncating division (`a.checked_div(b)`) matching `crates/mirage-world/src/eval.rs`. -/
def checkedDivI64 (a b : Int) : Except ErrCode Int :=
  if b == 0 then .error .E006_DIV_ZERO
  else if a == I64_MIN && b == -1 then .error .E003_OVERFLOW
  else checkedI64 (Int.tdiv a b)

/-- Rust truncating remainder (`a.checked_rem(b)`). -/
def checkedRemI64 (a b : Int) : Except ErrCode Int :=
  if b == 0 then .error .E006_DIV_ZERO
  else if a == I64_MIN && b == -1 then .error .E003_OVERFLOW
  else checkedI64 (Int.tmod a b)

def Val.asInt : Val → Except ErrCode Int
  | .int n | .budget n => .ok n
  | _ => .error .E001_RUNTIME_TYPE

def Val.asBool : Val → Except ErrCode Bool
  | .bool b => .ok b
  | _ => .error .E001_RUNTIME_TYPE

def Val.asStr : Val → Except ErrCode String
  | .str s => .ok s
  | _ => .error .E001_RUNTIME_TYPE

def isAsciiAlnumOrUnderscore (c : Char) : Bool :=
  ('a' ≤ c && c ≤ 'z') || ('A' ≤ c && c ≤ 'Z') || ('0' ≤ c && c ≤ '9') || c == '_'

def sanitizeAlnumStr (s : String) : String :=
  String.ofList (s.toList.filter isAsciiAlnumOrUnderscore)

def strHasSubstr (haystack needle : String) : Bool :=
  if needle.isEmpty then true else (haystack.splitOn needle).length > 1

def Val.asMapKey : Val → Except ErrCode MapKey
  | .str s => .ok (.str s)
  | .int n => .ok (.int n)
  | _ => .error .E001_RUNTIME_TYPE

@[simp] theorem MapKey.asMapKey_val (k : MapKey) : k.val.asMapKey = .ok k := by
  cases k <;> rfl

def evalBuiltin (op : BuiltinOp) (vals : List Val) : Except ErrCode Val :=
  match op, vals with
  | .mapEmpty, [] => .ok (.map [])
  | .mapLen, [.map xs] => .ok (.int xs.length)
  | .mapKeys, [.map xs] => .ok (.list (xs.map fun p => p.2.1.val))
  | .mapContains, [.map xs, k] => do
    .ok (.bool (xs.lookup (← k.asMapKey).text).isSome)
  | .mapLookup, [.map xs, k] => do
    .ok (((xs.lookup (← k.asMapKey).text).map fun p => Val.optionSome p.2).getD .optionNone)
  | .mapPut, [.map xs, k, v] => do
    let key ← k.asMapKey
    .ok (.map (mapInsert key.text (key, v) xs))
  | .mapGet, [.map xs, k, fallback] => do
    .ok (((xs.lookup (← k.asMapKey).text).map Prod.snd).getD fallback)
  | .bytesLen, [.bytes bs] | .untrustedLen, [.bytes bs] | .piiLen, [.bytes bs] =>
    .ok (.int bs.length)
  | .bytesGet, [.bytes bs, .int i] =>
    if i < 0 then .error .E009_BOUNDS
    else match bs[i.toNat]? with
      | some b => .ok (.int b.toNat)
      | none => .error .E009_BOUNDS
  | .bytesEq, [.bytes xs, .bytes ys] => .ok (.bool (xs == ys))
  | .strLen, [v] => do let s ← v.asStr; .ok (.int (Int.ofNat s.utf8ByteSize))
  | .strEq, [a, b] => do let sa ← a.asStr; let sb ← b.asStr; .ok (.bool (sa == sb))
  | .strConcat, [a, b] => do let sa ← a.asStr; let sb ← b.asStr; .ok (.str (sa ++ sb))
  | .strContains, [a, b] => do
    let sa ← a.asStr; let sb ← b.asStr
    .ok (.bool (strHasSubstr sa sb))
  | .strStartsWith, [a, b] => do
    let sa ← a.asStr; let sb ← b.asStr
    .ok (.bool (sa.startsWith sb))
  | .strEndsWith, [a, b] => do
    let sa ← a.asStr; let sb ← b.asStr
    .ok (.bool (sa.endsWith sb))
  | .intMin, [a, b] => do
    let ia ← a.asInt; let ib ← b.asInt
    .ok (.int (if ia ≤ ib then ia else ib))
  | .intMax, [a, b] => do
    let ia ← a.asInt; let ib ← b.asInt
    .ok (.int (if ia ≥ ib then ia else ib))
  | .intClamp, [x, lo, hi] => do
    let ix ← x.asInt; let ilo ← lo.asInt; let ihi ← hi.asInt
    if ilo > ihi then .error .E009_BOUNDS
    else .ok (.int (if ix < ilo then ilo else if ix > ihi then ihi else ix))
  | .optionIsSome, [v] =>
    match v with
    | .optionSome _ => .ok (.bool true)
    | .optionNone => .ok (.bool false)
    | _ => .error .E001_RUNTIME_TYPE
  | .optionUnwrapOr, [v, defV] =>
    match v with
    | .optionSome inner => .ok inner
    | .optionNone => .ok defV
    | _ => .error .E001_RUNTIME_TYPE
  | .listEmpty, [] => .ok (.list [])
  | .listLen, [.list xs] => .ok (.int (Int.ofNat xs.length))
  | .listGet, [.list xs, idxV] => do
    let i ← idxV.asInt
    if i < 0 then .error .E009_BOUNDS
    else match xs[i.toNat]? with
      | some v => .ok v
      | none => .error .E009_BOUNDS
  | .listGetOpt, [.list xs, idxV] => do
    let i ← idxV.asInt
    if i < 0 then .ok .optionNone
    else match xs[i.toNat]? with
      | some v => .ok (.optionSome v)
      | none => .ok .optionNone
  | .listPush, [.list xs, v] => .ok (.list (xs ++ [v]))
  | .listContains, [.list xs, v] => .ok (.bool (xs.contains v))
  | .trustLiteral, [v] | .unwrapTrusted, [v] | .piiWrap, [v] => .ok v
  | .untrustedLen, [v] | .piiLen, [v] => do
    let s ← v.asStr; .ok (.int (Int.ofNat s.utf8ByteSize))
  | .sanitizeAlnum, [v] => do
    let s ← v.asStr; .ok (.str (sanitizeAlnumStr s))
  | .sanitizeIntRange, [v, lo, hi] => do
    let iv ← v.asInt; let ilo ← lo.asInt; let ihi ← hi.asInt
    if ilo > ihi then .error .E009_BOUNDS
    else .ok (.int (if iv < ilo then ilo else if iv > ihi then ihi else iv))
  | .validateAlnum, [v] => do
    let s ← v.asStr
    if s.toList.all isAsciiAlnumOrUnderscore then .ok (.optionSome (.str s))
    else .ok .optionNone
  | .validateIntRange, [v, lo, hi] => do
    let iv ← v.asInt; let ilo ← lo.asInt; let ihi ← hi.asInt
    if ilo > ihi then .error .E009_BOUNDS
    else if ilo ≤ iv && iv ≤ ihi then .ok (.optionSome (.int iv))
    else .ok .optionNone
  | .redactPii, [_] => .ok (.str "[REDACTED]")
  | .piiEq, [a, b] => .ok (.bool (a == b))
  | .budgetRemaining, [v] | .budgetClose, [v] => do
    let n ← v.asInt; .ok (.int n)
  | .budgetSpend, [b, c] => do
    let rem ← b.asInt; let cost ← c.asInt
    if cost < 0 || cost > rem then .error .E010_BUDGET_EXHAUSTED
    else .ok (.budget (rem - cost))
  | _, _ => .error .E001_RUNTIME_TYPE

def evalArgsAux (go : List Val → IrExpr → Except ErrCode Val) (env : List Val)
    : List IrExpr → Except ErrCode (List Val)
  | [] => .ok []
  | a :: rest => do
    let av ← go env a
    let rvs ← evalArgsAux go env rest
    .ok (av :: rvs)

def evalFieldsAux (go : List Val → IrExpr → Except ErrCode Val) (env : List Val)
    : List (String × IrExpr) → Except ErrCode (List (String × Val))
  | [] => .ok []
  | (fname, fexpr) :: rest => do
    let fv ← go env fexpr
    let rfs ← evalFieldsAux go env rest
    .ok ((fname, fv) :: rfs)

def evalMatchArmsAux (go : List Val → IrExpr → Except ErrCode Val) (env : List Val) (sv : Val)
    : List (IrPat × IrExpr) → Except ErrCode Val
  | [] => .error .E007_MATCH_FAIL
  | (pat, body) :: rest =>
    match pat, sv with
    | .enumVariant _ v1, .enum _ v2 => if v1 == v2 then go env body else evalMatchArmsAux go env sv rest
    | .ok, .resultOk inner => go (inner :: env) body
    | .err, .resultErr inner => go (inner :: env) body
    | .some, .optionSome inner => go (inner :: env) body
    | .none, .optionNone => go env body
    | _, _ => evalMatchArmsAux go env sv rest

def evalForLoopAux (go : List Val → IrExpr → Except ErrCode Val) (env : List Val) (stepE : IrExpr)
    : Nat → Int → Val → Except ErrCode Val
  | 0, _, acc => .ok acc
  | k + 1, idx, acc => do
    let nextAcc ← go (acc :: .int idx :: env) stepE
    evalForLoopAux go env stepE k (idx + 1) nextAcc

/-- Fuel-indexed big-step evaluator on canonical de Bruijn IR (`env[0]` is newest binding). -/
def evalIr : Nat → List Val → IrExpr → Except ErrCode Val
  | 0, _, _ => .error .E008_FUEL_EXCEEDED
  | f + 1, env, e =>
    let go := evalIr f
    match e with
    | .intLit n => .ok (.int n)
    | .boolLit b => .ok (.bool b)
    | .bytesLit bs => .ok (.bytes bs)
    | .strLit s => .ok (.str s)
    | .var idx =>
      match env[idx]? with
      | some v => .ok v
      | none => .error .E001_RUNTIME_TYPE
    | .unary op sub => do
      let v ← go env sub
      match op with
      | .neg => do let n ← v.asInt; .ok (.int (← checkedI64 (-n)))
      | .not => do let b ← v.asBool; .ok (.bool (!b))
    | .binary .and l r => do
      let lv ← (← go env l).asBool
      if !lv then .ok (.bool false) else do
        let rv ← (← go env r).asBool
        .ok (.bool rv)
    | .binary .or l r => do
      let lv ← (← go env l).asBool
      if lv then .ok (.bool true) else do
        let rv ← (← go env r).asBool
        .ok (.bool rv)
    | .binary op l r => do
      let lv ← go env l
      let rv ← go env r
      match op with
      | .add => do .ok (.int (← checkedI64 ((← lv.asInt) + (← rv.asInt))))
      | .sub => do .ok (.int (← checkedI64 ((← lv.asInt) - (← rv.asInt))))
      | .mul => do .ok (.int (← checkedI64 ((← lv.asInt) * (← rv.asInt))))
      | .div => do .ok (.int (← checkedDivI64 (← lv.asInt) (← rv.asInt)))
      | .mod => do .ok (.int (← checkedRemI64 (← lv.asInt) (← rv.asInt)))
      | .eq => .ok (.bool (lv == rv))
      | .ne => .ok (.bool (lv != rv))
      | .lt => do .ok (.bool ((← lv.asInt) < (← rv.asInt)))
      | .le => do .ok (.bool ((← lv.asInt) ≤ (← rv.asInt)))
      | .gt => do .ok (.bool ((← lv.asInt) > (← rv.asInt)))
      | .ge => do .ok (.bool ((← lv.asInt) ≥ (← rv.asInt)))
      | .and | .or => .error .E001_RUNTIME_TYPE
    | .letE val body => do
      let v ← go env val
      go (v :: env) body
    | .ifE cond t el => do
      let c ← (← go env cond).asBool
      if c then go env t else go env el
    | .matchE scr arms => do
      let sv ← go env scr
      evalMatchArmsAux go env sv arms
    | .forFold loE hiE fuelMax initE stepE => do
      let lo ← (← go env loE).asInt
      let hi ← (← go env hiE).asInt
      let cap := if fuelMax ≤ LOOP_FUEL_HARD_MAX then fuelMax else LOOP_FUEL_HARD_MAX
      if hi < lo || hi - lo > cap then .error .E008_FUEL_EXCEEDED
      else do
        let initV ← go env initE
        evalForLoopAux go env stepE (hi - lo).toNat lo initV
    | .recordLit name fields => do
      let fvs ← evalFieldsAux go env fields
      .ok (.record name fvs)
    | .fieldAccess base field => do
      let bv ← go env base
      match bv with
      | .record _ fs =>
        match fs.find? (fun p => p.1 == field) with
        | some (_, v) => .ok v
        | none => .error .E004_FIELD
      | _ => .error .E001_RUNTIME_TYPE
    | .enumLit ename var => .ok (.enum ename var)
    | .resultOk inner => do .ok (.resultOk (← go env inner))
    | .resultErr inner => do .ok (.resultErr (← go env inner))
    | .optionSome inner => do .ok (.optionSome (← go env inner))
    | .optionNone => .ok .optionNone
    | .builtin op args => do
      let vs ← evalArgsAux go env args
      evalBuiltin op vs

/-- Entry point matching Rust `eval_brick`: `args` are in parameter order, reversed onto stack so last param is idx 0. -/
def evalBrick (ir : IrExpr) (args : List Val) : Except ErrCode Val :=
  evalIr 2048 args.reverse ir

end MirageCore
