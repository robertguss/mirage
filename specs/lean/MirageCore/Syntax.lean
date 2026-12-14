namespace MirageCore

inductive KeyKind where
  | str | int
  deriving Repr, BEq, DecidableEq

inductive MapKey where
  | str (s : String)
  | int (n : Int)
  deriving Repr, BEq, DecidableEq

def MapKey.kind : MapKey → KeyKind
  | .str _ => .str
  | .int _ => .int

def MapKey.text : MapKey → String
  | .str s => s
  | .int n => toString n

inductive Ty where
  | int
  | bool
  | str
  | bytes
  | budget
  | option (inner : Ty)
  | result (okTy errTy : Ty)
  | list (elem : Ty)
  | map (key : KeyKind) (value : Ty)
  | trusted (inner : Ty)
  | untrusted (inner : Ty)
  | pii (inner : Ty)
  | record (name : String)
  | enum (name : String)
  deriving Repr, BEq, DecidableEq

def KeyKind.ty : KeyKind → Ty
  | .str => .str
  | .int => .int

structure RecordDef where
  name : String
  fields : List (String × Ty)
  deriving Repr, BEq

structure EnumDef where
  name : String
  variants : List String
  deriving Repr, BEq

structure Schema where
  records : List RecordDef := []
  enums : List EnumDef := []
  deriving Repr, BEq

def Schema.findRecord (s : Schema) (name : String) : Option RecordDef :=
  s.records.find? (fun r => r.name == name)

def Schema.findEnum (s : Schema) (name : String) : Option EnumDef :=
  s.enums.find? (fun e => e.name == name)

def RecordDef.fieldTy (r : RecordDef) (fname : String) : Option Ty :=
  (r.fields.find? (fun p => p.1 == fname)).map Prod.snd

inductive UnOp where
  | neg
  | not
  deriving Repr, BEq, DecidableEq

inductive BinOp where
  | add | sub | mul | div | mod
  | eq | ne | lt | le | gt | ge
  | and | or
  deriving Repr, BEq, DecidableEq

inductive BuiltinOp where
  | mapEmpty | mapLen | mapKeys | mapContains | mapLookup | mapPut | mapGet
  | bytesLen | bytesGet | bytesEq
  | strLen | strEq | strConcat | strContains | strStartsWith | strEndsWith
  | intMin | intMax | intClamp
  | optionIsSome | optionUnwrapOr
  | listEmpty | listLen | listGet | listGetOpt | listPush | listContains
  | trustLiteral | unwrapTrusted | untrustedLen | sanitizeAlnum | sanitizeIntRange
  | validateAlnum | validateIntRange
  | redactPii | piiWrap | piiLen | piiEq
  | budgetRemaining | budgetSpend | budgetClose
  deriving Repr, BEq, DecidableEq

inductive MatchPat where
  | enumVariant (enumName variant : String)
  | ok (binder : String)
  | err (binder : String)
  | some (binder : String)
  | none
  deriving Repr, BEq

inductive Expr where
  | intLit (v : Int)
  | boolLit (b : Bool)
  | strLit (s : String)
  | bytesLit (bs : List UInt8)
  | var (name : String)
  | unary (op : UnOp) (e : Expr)
  | binary (op : BinOp) (l r : Expr)
  | letE (name : String) (ann : Option Ty) (val body : Expr)
  | ifE (cond thenBr elseBr : Expr)
  | matchE (scrutinee : Expr) (arms : List (MatchPat × Expr))
  | forFold (idxName : String) (lo hi : Expr) (fuelMax : Int) (accName : String) (init step : Expr)
  | recordLit (name : String) (fields : List (String × Expr))
  | recordSpread (name : String) (base : Expr) (overrides : List (String × Expr))
  | fieldAccess (base : Expr) (field : String)
  | enumLit (enumName variant : String)
  | resultOk (e : Expr)
  | resultErr (e : Expr)
  | optionSome (e : Expr)
  | optionNone
  | builtin (op : BuiltinOp) (args : List Expr)
  deriving Repr

/-- Canonical de Bruijn IR (alpha-equivalent representation). -/
inductive IrPat where
  | enumVariant (enumName variant : String)
  | ok
  | err
  | some
  | none
  deriving Repr, BEq

inductive IrExpr where
  | intLit (v : Int)
  | boolLit (b : Bool)
  | strLit (s : String)
  | bytesLit (bs : List UInt8)
  | var (idx : Nat)
  | unary (op : UnOp) (e : IrExpr)
  | binary (op : BinOp) (l r : IrExpr)
  | letE (val body : IrExpr)
  | ifE (cond thenBr elseBr : IrExpr)
  | matchE (scrutinee : IrExpr) (arms : List (IrPat × IrExpr))
  | forFold (lo hi : IrExpr) (fuelMax : Int) (init step : IrExpr)
  | recordLit (name : String) (fields : List (String × IrExpr))
  | fieldAccess (base : IrExpr) (field : String)
  | enumLit (enumName variant : String)
  | resultOk (e : IrExpr)
  | resultErr (e : IrExpr)
  | optionSome (e : IrExpr)
  | optionNone
  | builtin (op : BuiltinOp) (args : List IrExpr)
  deriving Repr, BEq

inductive Val where
  | int (n : Int)
  | bool (b : Bool)
  | str (s : String)
  | bytes (bs : List UInt8)
  | budget (n : Int)
  | list (xs : List Val)
  | map (entries : List (String × MapKey × Val))
  | record (name : String) (fields : List (String × Val))
  | enum (name variant : String)
  | optionSome (v : Val)
  | optionNone
  | resultOk (v : Val)
  | resultErr (v : Val)
  deriving Repr, BEq

def MapKey.val : MapKey → Val
  | .str s => .str s
  | .int n => .int n

inductive ErrCode where
  | T001_TYPE_MISMATCH
  | T002_UNKNOWN_VAR
  | T003_UNKNOWN_TYPE
  | T004_UNKNOWN_VARIANT
  | T005_NON_EXHAUSTIVE
  | T006_DUPLICATE_ARM
  | T007_UNKNOWN_FIELD
  | T008_DUP_FIELD
  | T009_MISSING_FIELD
  | T010_RESULT_TYPE_NEEDED
  | T011_ARITY
  | F001_LOOP_FUEL_EXCEEDED
  | S001_UNTRUSTED_CONTROL
  | S003_PII_LEAK
  | L001_BUDGET_USE_AFTER_MOVE
  | L002_BUDGET_LEAKED
  | L003_BUDGET_BRANCH_MISMATCH
  | E001_RUNTIME_TYPE
  | E003_OVERFLOW
  | E004_FIELD
  | E006_DIV_ZERO
  | E007_MATCH_FAIL
  | E008_FUEL_EXCEEDED
  | E009_BOUNDS
  | E010_BUDGET_EXHAUSTED
  deriving Repr, BEq, DecidableEq

def ErrCode.toString : ErrCode → String
  | .T001_TYPE_MISMATCH => "T001_TYPE_MISMATCH"
  | .T002_UNKNOWN_VAR => "T002_UNKNOWN_VAR"
  | .T003_UNKNOWN_TYPE => "T003_UNKNOWN_TYPE"
  | .T004_UNKNOWN_VARIANT => "T004_UNKNOWN_VARIANT"
  | .T005_NON_EXHAUSTIVE => "T005_NON_EXHAUSTIVE"
  | .T006_DUPLICATE_ARM => "T006_DUPLICATE_ARM"
  | .T007_UNKNOWN_FIELD => "T007_UNKNOWN_FIELD"
  | .T008_DUP_FIELD => "T008_DUP_FIELD"
  | .T009_MISSING_FIELD => "T009_MISSING_FIELD"
  | .T010_RESULT_TYPE_NEEDED => "T010_RESULT_TYPE_NEEDED"
  | .T011_ARITY => "T011_ARITY"
  | .F001_LOOP_FUEL_EXCEEDED => "F001_LOOP_FUEL_EXCEEDED"
  | .S001_UNTRUSTED_CONTROL => "S001_UNTRUSTED_CONTROL"
  | .S003_PII_LEAK => "S003_PII_LEAK"
  | .L001_BUDGET_USE_AFTER_MOVE => "L001_BUDGET_USE_AFTER_MOVE"
  | .L002_BUDGET_LEAKED => "L002_BUDGET_LEAKED"
  | .L003_BUDGET_BRANCH_MISMATCH => "L003_BUDGET_BRANCH_MISMATCH"
  | .E001_RUNTIME_TYPE => "E001_RUNTIME_TYPE"
  | .E003_OVERFLOW => "E003_OVERFLOW"
  | .E004_FIELD => "E004_FIELD"
  | .E006_DIV_ZERO => "E006_DIV_ZERO"
  | .E007_MATCH_FAIL => "E007_MATCH_FAIL"
  | .E008_FUEL_EXCEEDED => "E008_FUEL_EXCEEDED"
  | .E009_BOUNDS => "E009_BOUNDS"
  | .E010_BUDGET_EXHAUSTED => "E010_BUDGET_EXHAUSTED"

structure Brick where
  name : String
  params : List (String × Ty)
  returnTy : Ty
  body : Expr
  deriving Repr

/-- Sugar desugaring for `guard (cond) else { alt }; rest` (matches `parser.rs`). -/
def desugarGuard (cond alt rest : Expr) : Expr :=
  .ifE cond rest alt

end MirageCore
