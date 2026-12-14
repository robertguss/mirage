import MirageCore.Syntax

namespace MirageCore

def LOOP_FUEL_HARD_MAX : Int := 1024

/-- Depth-bounded type containment predicates matching `crates/mirage-ir/src/types.rs`. -/
def tyContainsPii (s : Schema) : Nat → Ty → Bool
  | 0, _ => false
  | _ + 1, .pii _ => true
  | d + 1, .option t => tyContainsPii s d t
  | d + 1, .result a b => tyContainsPii s d a || tyContainsPii s d b
  | d + 1, .list t | d + 1, .map _ t => tyContainsPii s d t
  | d + 1, .trusted t => tyContainsPii s d t
  | d + 1, .untrusted t => tyContainsPii s d t
  | d + 1, .record rn =>
    match s.findRecord rn with
    | some r => r.fields.any (fun p => tyContainsPii s d p.2)
    | none => false
  | _ + 1, _ => false

def tyContainsUntrusted (s : Schema) : Nat → Ty → Bool
  | 0, _ => false
  | _ + 1, .untrusted _ => true
  | d + 1, .option t => tyContainsUntrusted s d t
  | d + 1, .result a b => tyContainsUntrusted s d a || tyContainsUntrusted s d b
  | d + 1, .list t | d + 1, .map _ t => tyContainsUntrusted s d t
  | d + 1, .trusted t => tyContainsUntrusted s d t
  | d + 1, .pii t => tyContainsUntrusted s d t
  | d + 1, .record rn =>
    match s.findRecord rn with
    | some r => r.fields.any (fun p => tyContainsUntrusted s d p.2)
    | none => false
  | _ + 1, _ => false

def tyContainsTrusted (s : Schema) : Nat → Ty → Bool
  | 0, _ => false
  | _ + 1, .trusted _ => true
  | d + 1, .option t => tyContainsTrusted s d t
  | d + 1, .result a b => tyContainsTrusted s d a || tyContainsTrusted s d b
  | d + 1, .list t | d + 1, .map _ t => tyContainsTrusted s d t
  | d + 1, .untrusted t => tyContainsTrusted s d t
  | d + 1, .pii t => tyContainsTrusted s d t
  | d + 1, .record rn =>
    match s.findRecord rn with
    | some r => r.fields.any (fun p => tyContainsTrusted s d p.2)
    | none => false
  | _ + 1, _ => false

def tyContainsBudget (s : Schema) : Nat → Ty → Bool
  | 0, _ => false
  | _ + 1, .budget => true
  | d + 1, .option t => tyContainsBudget s d t
  | d + 1, .result a b => tyContainsBudget s d a || tyContainsBudget s d b
  | d + 1, .list t | d + 1, .map _ t => tyContainsBudget s d t
  | d + 1, .trusted t => tyContainsBudget s d t
  | d + 1, .untrusted t => tyContainsBudget s d t
  | d + 1, .pii t => tyContainsBudget s d t
  | d + 1, .record rn =>
    match s.findRecord rn with
    | some r => r.fields.any (fun p => tyContainsBudget s d p.2)
    | none => false
  | _ + 1, _ => false

def containsPii (s : Schema) (t : Ty) : Bool := tyContainsPii s 16 t
def containsUntrusted (s : Schema) (t : Ty) : Bool := tyContainsUntrusted s 16 t
def containsTrusted (s : Schema) (t : Ty) : Bool := tyContainsTrusted s 16 t
def containsBudget (s : Schema) (t : Ty) : Bool := tyContainsBudget s 16 t

def checkAssignable (s : Schema) (got expected : Ty) : Except ErrCode Unit :=
  if got = expected then .ok ()
  else if containsPii s got && !containsPii s expected then .error .S003_PII_LEAK
  else if containsUntrusted s got && !containsUntrusted s expected then .error .S001_UNTRUSTED_CONTROL
  else .error .T001_TYPE_MISMATCH

structure Binding where
  id : Nat
  name : String
  ty : Ty
  untrustedOrigin : Bool
  piiOrigin : Bool
  deriving Repr, BEq

structure CheckState where
  stack : List Binding := []   -- head is top-of-stack (de Bruijn index 0)
  nextId : Nat := 0
  consumed : List Nat := []    -- set of consumed Budget binding IDs
  deriving Repr, BEq

def CheckState.isConsumed (st : CheckState) (bid : Nat) : Bool :=
  st.consumed.contains bid

def CheckState.markConsumed (st : CheckState) (bid : Nat) : CheckState :=
  if st.consumed.contains bid then st else { st with consumed := bid :: st.consumed }

def CheckState.pushBinding (s : Schema) (st : CheckState) (name : String) (ty : Ty) (unt pii : Bool) : Nat × CheckState :=
  let bid := st.nextId
  let b : Binding := {
    id := bid,
    name := name,
    ty := ty,
    untrustedOrigin := unt || containsUntrusted s ty,
    piiOrigin := pii || containsPii s ty
  }
  (bid, { st with stack := b :: st.stack, nextId := bid + 1 })

def CheckState.popBinding (st : CheckState) : CheckState :=
  { st with stack := st.stack.tail }

def lookupBindingAux : List Binding → String → Nat → Option (Nat × Binding)
  | [], _, _ => none
  | b :: rest, name, idx =>
    if b.name == name then some (idx, b) else lookupBindingAux rest name (idx + 1)

def CheckState.lookup (st : CheckState) (name : String) : Option (Nat × Binding) :=
  lookupBindingAux st.stack name 0

def outerConsumed (st : CheckState) (saved : List Nat) : List Nat :=
  let keep := st.consumed.filter (fun bid => saved.contains bid || st.stack.any (fun b => b.id == bid))
  keep.eraseDups.mergeSort (· ≤ ·)

def sameIdSet (a b : List Nat) : Bool :=
  a.eraseDups.mergeSort (· ≤ ·) == b.eraseDups.mergeSort (· ≤ ·)

structure CheckOut where
  ir : IrExpr
  ty : Ty
  untrustedTaint : Bool
  piiTaint : Bool
  didSpend : Bool
  usedPrivSink : Bool
  state : CheckState
  deriving Repr

def CheckOut.pure (ir : IrExpr) (ty : Ty) (st : CheckState) : CheckOut :=
  { ir, ty, untrustedTaint := false, piiTaint := false, didSpend := false, usedPrivSink := false, state := st }

def CheckOut.fromSub (ir : IrExpr) (ty : Ty) (a : CheckOut) : CheckOut :=
  { ir, ty, untrustedTaint := a.untrustedTaint, piiTaint := a.piiTaint,
    didSpend := a.didSpend, usedPrivSink := a.usedPrivSink, state := a.state }

def CheckOut.fromTwo (ir : IrExpr) (ty : Ty) (a b : CheckOut) : CheckOut :=
  { ir, ty,
    untrustedTaint := a.untrustedTaint || b.untrustedTaint,
    piiTaint := a.piiTaint || b.piiTaint,
    didSpend := a.didSpend || b.didSpend,
    usedPrivSink := a.usedPrivSink || b.usedPrivSink,
    state := b.state }

def CheckOut.fromThree (ir : IrExpr) (ty : Ty) (a b c : CheckOut) : CheckOut :=
  { ir, ty,
    untrustedTaint := a.untrustedTaint || b.untrustedTaint || c.untrustedTaint,
    piiTaint := a.piiTaint || b.piiTaint || c.piiTaint,
    didSpend := a.didSpend || b.didSpend || c.didSpend,
    usedPrivSink := a.usedPrivSink || b.usedPrivSink || c.usedPrivSink,
    state := c.state }

def bindMatchPat (s : Schema) (st : CheckState) (scr : CheckOut) (pat : MatchPat)
    : Except ErrCode (IrPat × String × Option (Nat × Bool) × CheckState) :=
  match scr.ty, pat with
  | .enum ename, .enumVariant en var =>
    if ename != en then .error .T001_TYPE_MISMATCH
    else match s.findEnum ename with
      | none => .error .T003_UNKNOWN_TYPE
      | some edef =>
        if edef.variants.contains var then .ok (.enumVariant ename var, var, none, st)
        else .error .T004_UNKNOWN_VARIANT
  | .result okTy _, .ok bname =>
    let (bid, st') := st.pushBinding s bname okTy scr.untrustedTaint scr.piiTaint
    .ok (.ok, "Ok", some (bid, containsBudget s okTy), st')
  | .result _ errTy, .err bname =>
    let (bid, st') := st.pushBinding s bname errTy scr.untrustedTaint scr.piiTaint
    .ok (.err, "Err", some (bid, containsBudget s errTy), st')
  | .option innerTy, .some bname =>
    let (bid, st') := st.pushBinding s bname innerTy scr.untrustedTaint scr.piiTaint
    .ok (.some, "Some", some (bid, containsBudget s innerTy), st')
  | .option _, .none =>
    .ok (.none, "None", none, st)
  | _, _ => .error .T001_TYPE_MISMATCH

def verifyExhaustive (s : Schema) (scrTy : Ty) (seen : List String) : Except ErrCode Unit :=
  match scrTy with
  | .enum ename =>
    match s.findEnum ename with
    | none => .error .T003_UNKNOWN_TYPE
    | some edef =>
      if edef.variants.all (fun v => seen.contains v) then .ok ()
      else .error .T005_NON_EXHAUSTIVE
  | .result _ _ =>
    if seen.contains "Ok" && seen.contains "Err" then .ok () else .error .T005_NON_EXHAUSTIVE
  | .option _ =>
    if seen.contains "Some" && seen.contains "None" then .ok () else .error .T005_NON_EXHAUSTIVE
  | _ => .error .T001_TYPE_MISMATCH

mutual
def exprDepth : Expr → Nat
  | .intLit _ | .boolLit _ | .strLit _ | .bytesLit _ | .var _ | .enumLit _ _ | .optionNone => 1
  | .unary _ e | .fieldAccess e _ | .resultOk e | .resultErr e | .optionSome e => 1 + exprDepth e
  | .binary _ l r | .letE _ _ l r => 1 + max (exprDepth l) (exprDepth r)
  | .ifE c t e => 1 + max (exprDepth c) (max (exprDepth t) (exprDepth e))
  | .forFold _ lo hi _ _ init step =>
    1 + max (max (exprDepth lo) (exprDepth hi)) (max (exprDepth init) (exprDepth step))
  | .matchE scr arms => 1 + max (exprDepth scr) (exprDepthArms arms)
  | .recordLit _ fs => 1 + exprDepthFields fs
  | .recordSpread _ base ovs => 1 + max (exprDepth base) (exprDepthFields ovs)
  | .builtin _ args => 1 + exprDepthList args

def exprDepthList : List Expr → Nat
  | [] => 0
  | e :: rest => max (exprDepth e) (exprDepthList rest)

def exprDepthFields : List (String × Expr) → Nat
  | [] => 0
  | (_, e) :: rest => max (exprDepth e) (exprDepthFields rest)

def exprDepthArms : List (MatchPat × Expr) → Nat
  | [] => 0
  | (_, e) :: rest => max (exprDepth e) (exprDepthArms rest)
end

def checkMatchArmsAux (s : Schema)
    (go : CheckState → Expr → Option Ty → Except ErrCode CheckOut)
    (scr : CheckOut) (saved : List Nat) (curSt : CheckState)
    (rem : List (MatchPat × Expr)) (seen : List String)
    (resTy : Option Ty) (firstOuter : Option (List Nat))
    (unt pii sp priv : Bool) (acc : List (IrPat × IrExpr))
    : Except ErrCode (Ty × Bool × Bool × Bool × Bool × List (IrPat × IrExpr) × CheckState) :=
  match rem with
  | [] => do
    verifyExhaustive s scr.ty seen
    match resTy with
    | none => .error .T005_NON_EXHAUSTIVE
    | some rt => .ok (rt, unt, pii, sp, priv, acc.reverse, curSt)
  | (pat, armBody) :: rest => do
    let st0 := { curSt with consumed := saved }
    let (patIr, tag, pushed, st1) ← bindMatchPat s st0 scr pat
    if seen.contains tag then .error .T006_DUPLICATE_ARM
    else do
      let armOut ← go st1 armBody resTy
      let stAfterPop ← (match pushed with
        | none => .ok armOut.state
        | some (bid, isBud) =>
          let popped := armOut.state.popBinding
          if isBud && !popped.isConsumed bid then .error .L002_BUDGET_LEAKED
          else .ok popped)
      let nextResTy ← (match resTy with
        | some rt => do checkAssignable s armOut.ty rt; .ok rt
        | none => .ok armOut.ty)
      let outer := outerConsumed stAfterPop saved
      let nextFirst ← (match firstOuter with
        | some fc =>
          if !sameIdSet fc outer then .error .L003_BUDGET_BRANCH_MISMATCH
          else .ok fc
        | none => .ok outer)
      checkMatchArmsAux s go scr saved { stAfterPop with consumed := nextFirst } rest (tag :: seen)
        (some nextResTy) (some nextFirst)
        (unt || armOut.untrustedTaint) (pii || armOut.piiTaint)
        (sp || armOut.didSpend) (priv || armOut.usedPrivSink)
        ((patIr, armOut.ir) :: acc)

def checkRecordFieldsAux (s : Schema) (rdef : RecordDef)
    (go : CheckState → Expr → Option Ty → Except ErrCode CheckOut)
    (curSt : CheckState) (rem : List (String × Expr))
    (prov : List (String × CheckOut))
    : Except ErrCode (List (String × CheckOut) × CheckState) :=
  match rem with
  | [] => .ok (prov, curSt)
  | (fname, fexpr) :: rest =>
    match rdef.fieldTy fname with
    | none => .error .T007_UNKNOWN_FIELD
    | some fty =>
      if prov.any (fun p => p.1 == fname) then .error .T008_DUP_FIELD
      else do
        let out ← go curSt fexpr (some fty)
        checkAssignable s out.ty fty
        checkRecordFieldsAux s rdef go out.state rest ((fname, out) :: prov)

def assembleRecordAux (prov : List (String × CheckOut))
    (rem : List (String × Ty)) (acc : List (String × IrExpr))
    (u p sp pr : Bool)
    : Except ErrCode (List (String × IrExpr) × Bool × Bool × Bool × Bool) :=
  match rem with
  | [] => .ok (acc.reverse, u, p, sp, pr)
  | (fname, _) :: rest =>
    match prov.find? (fun pair => pair.1 == fname) with
    | none => .error .T009_MISSING_FIELD
    | some (_, out) =>
      assembleRecordAux prov rest ((fname, out.ir) :: acc)
        (u || out.untrustedTaint) (p || out.piiTaint) (sp || out.didSpend) (pr || out.usedPrivSink)

def checkSpreadOvsAux (s : Schema) (rdef : RecordDef)
    (go : CheckState → Expr → Option Ty → Except ErrCode CheckOut)
    (curSt : CheckState) (rem : List (String × Expr))
    (prov : List (String × CheckOut))
    : Except ErrCode (List (String × CheckOut) × CheckState) :=
  match rem with
  | [] => .ok (prov, curSt)
  | (fname, fexpr) :: rest =>
    match rdef.fieldTy fname with
    | none => .error .T007_UNKNOWN_FIELD
    | some fty =>
      if prov.any (fun pair => pair.1 == fname) then .error .T008_DUP_FIELD
      else if containsBudget s fty then .error .L002_BUDGET_LEAKED
      else do
        let out ← go curSt fexpr (some fty)
        checkAssignable s out.ty fty
        checkSpreadOvsAux s rdef go out.state rest ((fname, out) :: prov)

def assembleSpreadAux (s : Schema) (prov : List (String × CheckOut))
    (rem : List (String × Ty)) (acc : List (String × IrExpr))
    (u p sp pr inhAny inhU inhP : Bool)
    : List (String × IrExpr) × Bool × Bool × Bool × Bool × Bool × Bool × Bool :=
  match rem with
  | [] => (acc.reverse, u, p, sp, pr, inhAny, inhU, inhP)
  | (fname, fty) :: rest =>
    match prov.find? (fun pair => pair.1 == fname) with
    | some (_, out) =>
      assembleSpreadAux s prov rest ((fname, out.ir) :: acc)
        (u || out.untrustedTaint) (p || out.piiTaint) (sp || out.didSpend) (pr || out.usedPrivSink)
        inhAny inhU inhP
    | none =>
      assembleSpreadAux s prov rest ((fname, .fieldAccess (.var 0) fname) :: acc)
        u p sp pr true (inhU || containsUntrusted s fty) (inhP || containsPii s fty)

/-- Total, fuel-indexed Mirage type & membrane checker matching `crates/mirage-lang/src/checker.rs`. -/
def checkExprAux (s : Schema) : Nat → CheckState → Expr → Option Ty → Except ErrCode CheckOut
  | 0, _, _, _ => .error .T001_TYPE_MISMATCH
  | fuel + 1, st, e, expected =>
    let go := checkExprAux s fuel
    match e with
    | .intLit v => .ok (CheckOut.pure (.intLit v) .int st)
    | .boolLit b => .ok (CheckOut.pure (.boolLit b) .bool st)
    | .bytesLit bs => .ok (CheckOut.pure (.bytesLit bs) .bytes st)
    | .strLit str => .ok (CheckOut.pure (.strLit str) .str st)
    | .var name =>
      match st.lookup name with
      | none => .error .T002_UNKNOWN_VAR
      | some (idx, b) =>
        let taint := b.untrustedOrigin || containsUntrusted s b.ty
        let pii := b.piiOrigin || containsPii s b.ty
        if containsBudget s b.ty then
          if st.isConsumed b.id then .error .L001_BUDGET_USE_AFTER_MOVE
          else .ok { ir := .var idx, ty := b.ty, untrustedTaint := taint, piiTaint := pii,
                     didSpend := false, usedPrivSink := false, state := st.markConsumed b.id }
        else
          .ok { ir := .var idx, ty := b.ty, untrustedTaint := taint, piiTaint := pii,
                didSpend := false, usedPrivSink := false, state := st }
    | .unary op inner =>
      let want := match op with | .neg => Ty.int | .not => Ty.bool
      do
        let sub ← go st inner (some want)
        checkAssignable s sub.ty want
        .ok (CheckOut.fromSub (.unary op sub.ir) want sub)
    | .binary op left right => do
      let l ← go st left none
      let r ← go l.state right (some l.ty)
      let outTy ← match op with
        | .add | .sub | .mul | .div | .mod => do
          checkAssignable s l.ty .int
          checkAssignable s r.ty .int
          .ok Ty.int
        | .lt | .le | .gt | .ge => do
          checkAssignable s l.ty .int
          checkAssignable s r.ty .int
          .ok Ty.bool
        | .and | .or => do
          checkAssignable s l.ty .bool
          checkAssignable s r.ty .bool
          .ok Ty.bool
        | .eq | .ne => do
          checkAssignable s r.ty l.ty
          if containsPii s l.ty then .error .S003_PII_LEAK
          else if containsBudget s l.ty then .error .L001_BUDGET_USE_AFTER_MOVE
          else .ok Ty.bool
      .ok (CheckOut.fromTwo (.binary op l.ir r.ir) outTy l r)
    | .letE name ann val body => do
      let v ← go st val ann
      if let some aty := ann then checkAssignable s v.ty aty
      let isBud := containsBudget s v.ty
      let (bid, st1) := v.state.pushBinding s name v.ty v.untrustedTaint v.piiTaint
      let bod ← go st1 body expected
      let st2 := bod.state.popBinding
      if isBud && !st2.isConsumed bid then .error .L002_BUDGET_LEAKED
      else .ok {
        ir := .letE v.ir bod.ir,
        ty := bod.ty,
        untrustedTaint := bod.untrustedTaint,
        piiTaint := bod.piiTaint,
        didSpend := v.didSpend || bod.didSpend,
        usedPrivSink := v.usedPrivSink || bod.usedPrivSink,
        state := st2
      }
    | .ifE cond thenBr elseBr => do
      let c ← go st cond (some .bool)
      checkAssignable s c.ty .bool
      let saved := c.state.consumed
      let (t, atSet, el, aeSet, finalSt) ←
        match expected, thenBr with
        | none, .optionNone => do
          let el ← go c.state elseBr none
          let ae := outerConsumed el.state saved
          let t ← go { el.state with consumed := saved } thenBr (some el.ty)
          checkAssignable s t.ty el.ty
          let atS := outerConsumed t.state saved
          .ok (t, atS, el, ae, { t.state with consumed := ae })
        | _, _ => do
          let t ← go c.state thenBr expected
          let atS := outerConsumed t.state saved
          let el ← go { t.state with consumed := saved } elseBr (some t.ty)
          checkAssignable s el.ty t.ty
          let ae := outerConsumed el.state saved
          .ok (t, atS, el, ae, { el.state with consumed := ae })
      if !sameIdSet atSet aeSet then .error .L003_BUDGET_BRANCH_MISMATCH
      else
        let priv := containsTrusted s t.ty || t.didSpend || el.didSpend || t.usedPrivSink || el.usedPrivSink
        if c.untrustedTaint && priv then .error .S001_UNTRUSTED_CONTROL
        else if c.piiTaint && !containsPii s t.ty then .error .S003_PII_LEAK
        else .ok {
          ir := .ifE c.ir t.ir el.ir,
          ty := t.ty,
          untrustedTaint := c.untrustedTaint || t.untrustedTaint || el.untrustedTaint,
          piiTaint := c.piiTaint || t.piiTaint || el.piiTaint,
          didSpend := c.didSpend || t.didSpend || el.didSpend,
          usedPrivSink := c.usedPrivSink || t.usedPrivSink || el.usedPrivSink,
          state := finalSt
        }
    | .matchE scrutinee arms =>
      if arms.isEmpty then .error .T005_NON_EXHAUSTIVE
      else do
        let scr ← go st scrutinee none
        let saved := scr.state.consumed
        let (outTy, u, p, sp, pr, armIrs, endSt) ←
          checkMatchArmsAux s go scr saved scr.state arms [] expected none
            scr.untrustedTaint scr.piiTaint scr.didSpend scr.usedPrivSink []
        let privileged := containsTrusted s outTy || sp || pr
        if scr.untrustedTaint && privileged then .error .S001_UNTRUSTED_CONTROL
        else if scr.piiTaint && !containsPii s outTy then .error .S003_PII_LEAK
        else .ok {
          ir := .matchE scr.ir armIrs, ty := outTy,
          untrustedTaint := u, piiTaint := p, didSpend := sp, usedPrivSink := pr, state := endSt
        }
    | .forFold idxName lo hi fuelMax accName init step =>
      if fuelMax ≤ 0 || fuelMax > LOOP_FUEL_HARD_MAX then .error .F001_LOOP_FUEL_EXCEEDED
      else do
        let sOut ← go st lo (some .int)
        checkAssignable s sOut.ty .int
        let eOut ← go sOut.state hi (some .int)
        checkAssignable s eOut.ty .int
        let initOut ← go eOut.state init none
        if containsBudget s initOut.ty then .error .L001_BUDGET_USE_AFTER_MOVE
        else do
          let saved := initOut.state.consumed
          let (_, st1) := initOut.state.pushBinding s idxName .int
            (sOut.untrustedTaint || eOut.untrustedTaint) (sOut.piiTaint || eOut.piiTaint)
          let (_, st2) := st1.pushBinding s accName initOut.ty initOut.untrustedTaint initOut.piiTaint
          let stepOut ← go st2 step (some initOut.ty)
          let stEnd := stepOut.state.popBinding.popBinding
          checkAssignable s stepOut.ty initOut.ty
          if !sameIdSet stEnd.consumed saved then .error .L001_BUDGET_USE_AFTER_MOVE
          else
            let priv := containsTrusted s initOut.ty || initOut.didSpend || stepOut.didSpend
              || initOut.usedPrivSink || stepOut.usedPrivSink
            if (sOut.untrustedTaint || eOut.untrustedTaint) && priv then .error .S001_UNTRUSTED_CONTROL
            else if (sOut.piiTaint || eOut.piiTaint) && !containsPii s initOut.ty then .error .S003_PII_LEAK
            else .ok {
              ir := .forFold sOut.ir eOut.ir fuelMax initOut.ir stepOut.ir,
              ty := initOut.ty,
              untrustedTaint := sOut.untrustedTaint || eOut.untrustedTaint || initOut.untrustedTaint || stepOut.untrustedTaint,
              piiTaint := sOut.piiTaint || eOut.piiTaint || initOut.piiTaint || stepOut.piiTaint,
              didSpend := sOut.didSpend || eOut.didSpend || initOut.didSpend || stepOut.didSpend,
              usedPrivSink := sOut.usedPrivSink || eOut.usedPrivSink || initOut.usedPrivSink || stepOut.usedPrivSink,
              state := stEnd
            }
    | .recordLit rname fields =>
      match s.findRecord rname with
      | none => .error .T003_UNKNOWN_TYPE
      | some rdef => do
        let (prov, endSt) ← checkRecordFieldsAux s rdef go st fields []
        let (ordered, u, p, sp, pr) ← assembleRecordAux prov rdef.fields [] false false false false
        .ok { ir := .recordLit rname ordered, ty := .record rname,
              untrustedTaint := u, piiTaint := p, didSpend := sp, usedPrivSink := pr, state := endSt }
    | .recordSpread rname base overrides =>
      match s.findRecord rname with
      | none => .error .T003_UNKNOWN_TYPE
      | some rdef => do
        let recTy := Ty.record rname
        let baseOut ← go st base (some recTy)
        checkAssignable s baseOut.ty recTy
        let (_, st1) := baseOut.state.pushBinding s "$spread" recTy baseOut.untrustedTaint baseOut.piiTaint
        let (prov, stAfter) ← checkSpreadOvsAux s rdef go st1 overrides []
        let endSt := stAfter.popBinding
        let (ordered, u, p, sp, pr, inhAny, inhU, inhP) :=
          assembleSpreadAux s prov rdef.fields [] false false baseOut.didSpend baseOut.usedPrivSink false false false
        .ok {
          ir := .letE baseOut.ir (.recordLit rname ordered),
          ty := recTy,
          untrustedTaint := u || (inhAny && (baseOut.untrustedTaint || inhU)),
          piiTaint := p || (inhAny && (baseOut.piiTaint || inhP)),
          didSpend := sp, usedPrivSink := pr, state := endSt
        }
    | .fieldAccess base field => do
      let b ← go st base none
      match b.ty with
      | .record rname =>
        match s.findRecord rname with
        | none => .error .T003_UNKNOWN_TYPE
        | some rdef =>
          match rdef.fieldTy field with
          | none => .error .T007_UNKNOWN_FIELD
          | some fty =>
            .ok {
              ir := .fieldAccess b.ir field, ty := fty,
              untrustedTaint := b.untrustedTaint || containsUntrusted s fty,
              piiTaint := b.piiTaint || containsPii s fty,
              didSpend := b.didSpend, usedPrivSink := b.usedPrivSink, state := b.state
            }
      | _ => .error .T007_UNKNOWN_FIELD
    | .enumLit ename var =>
      match s.findEnum ename with
      | none => .error .T003_UNKNOWN_TYPE
      | some edef =>
        if edef.variants.contains var then .ok (CheckOut.pure (.enumLit ename var) (.enum ename) st)
        else .error .T004_UNKNOWN_VARIANT
    | .resultOk inner =>
      match expected with
      | some (.result okTy errTy) => do
        let sub ← go st inner (some okTy)
        checkAssignable s sub.ty okTy
        .ok (CheckOut.fromSub (.resultOk sub.ir) (.result okTy errTy) sub)
      | _ => .error .T010_RESULT_TYPE_NEEDED
    | .resultErr inner =>
      match expected with
      | some (.result okTy errTy) => do
        let sub ← go st inner (some errTy)
        checkAssignable s sub.ty errTy
        .ok (CheckOut.fromSub (.resultErr sub.ir) (.result okTy errTy) sub)
      | _ => .error .T010_RESULT_TYPE_NEEDED
    | .optionSome inner => do
      let expInner := match expected with | some (.option t) => some t | _ => none
      let sub ← go st inner expInner
      if let some t := expInner then checkAssignable s sub.ty t
      .ok (CheckOut.fromSub (.optionSome sub.ir) (.option sub.ty) sub)
    | .optionNone =>
      match expected with
      | some (.option inner) => .ok (CheckOut.pure .optionNone (.option inner) st)
      | _ => .error .T010_RESULT_TYPE_NEEDED
    | .builtin op args =>
      match op, args with
      | .strLen, [a] => do
        let o ← go st a (some .str); checkAssignable s o.ty .str
        .ok (CheckOut.fromSub (.builtin op [o.ir]) .int o)
      | .strEq, [a, b] | .strContains, [a, b] | .strStartsWith, [a, b] | .strEndsWith, [a, b] => do
        let oa ← go st a (some .str); checkAssignable s oa.ty .str
        let ob ← go oa.state b (some .str); checkAssignable s ob.ty .str
        .ok (CheckOut.fromTwo (.builtin op [oa.ir, ob.ir]) .bool oa ob)
      | .strConcat, [a, b] => do
        let oa ← go st a (some .str); checkAssignable s oa.ty .str
        let ob ← go oa.state b (some .str); checkAssignable s ob.ty .str
        .ok (CheckOut.fromTwo (.builtin op [oa.ir, ob.ir]) .str oa ob)
      | .intMin, [a, b] | .intMax, [a, b] => do
        let oa ← go st a (some .int); checkAssignable s oa.ty .int
        let ob ← go oa.state b (some .int); checkAssignable s ob.ty .int
        .ok (CheckOut.fromTwo (.builtin op [oa.ir, ob.ir]) .int oa ob)
      | .intClamp, [a, b, c] => do
        let oa ← go st a (some .int); checkAssignable s oa.ty .int
        let ob ← go oa.state b (some .int); checkAssignable s ob.ty .int
        let oc ← go ob.state c (some .int); checkAssignable s oc.ty .int
        .ok (CheckOut.fromThree (.builtin op [oa.ir, ob.ir, oc.ir]) .int oa ob oc)
      | .optionIsSome, [a] => do
        let o ← go st a none
        match o.ty with
        | .option inner =>
          if containsBudget s inner then .error .L002_BUDGET_LEAKED
          else .ok (CheckOut.fromSub (.builtin op [o.ir]) .bool o)
        | _ => .error .T001_TYPE_MISMATCH
      | .optionUnwrapOr, [a, b] => do
        let oa ← go st a none
        match oa.ty with
        | .option inner =>
          if containsBudget s inner then .error .L002_BUDGET_LEAKED
          else do
            let ob ← go oa.state b (some inner); checkAssignable s ob.ty inner
            .ok (CheckOut.fromTwo (.builtin op [oa.ir, ob.ir]) inner oa ob)
        | _ => .error .T001_TYPE_MISMATCH
      | .listEmpty, [] =>
        match expected with
        | some (.list el) => .ok (CheckOut.pure (.builtin op []) (.list el) st)
        | _ => .error .T010_RESULT_TYPE_NEEDED
      | .listLen, [a] => do
        let o ← go st a none
        match o.ty with
        | .list _ => .ok (CheckOut.fromSub (.builtin op [o.ir]) .int o)
        | _ => .error .T001_TYPE_MISMATCH
      | .listGet, [a, b] => do
        let oa ← go st a none
        match oa.ty with
        | .list el => do
          let ob ← go oa.state b (some .int); checkAssignable s ob.ty .int
          .ok (CheckOut.fromTwo (.builtin op [oa.ir, ob.ir]) el oa ob)
        | _ => .error .T001_TYPE_MISMATCH
      | .listGetOpt, [a, b] => do
        let oa ← go st a none
        match oa.ty with
        | .list el => do
          let ob ← go oa.state b (some .int); checkAssignable s ob.ty .int
          .ok (CheckOut.fromTwo (.builtin op [oa.ir, ob.ir]) (.option el) oa ob)
        | _ => .error .T001_TYPE_MISMATCH
      | .listPush, [a, b] => do
        let oa ← go st a none
        match oa.ty with
        | .list el => do
          let ob ← go oa.state b (some el); checkAssignable s ob.ty el
          .ok (CheckOut.fromTwo (.builtin op [oa.ir, ob.ir]) (.list el) oa ob)
        | _ => .error .T001_TYPE_MISMATCH
      | .listContains, [a, b] => do
        let oa ← go st a none
        match oa.ty with
        | .list el => do
          let ob ← go oa.state b (some el); checkAssignable s ob.ty el
          .ok (CheckOut.fromTwo (.builtin op [oa.ir, ob.ir]) .bool oa ob)
        | _ => .error .T001_TYPE_MISMATCH
      | .trustLiteral, [a] => do
        let sub ← go st a none
        if sub.untrustedTaint || containsUntrusted s sub.ty then .error .S001_UNTRUSTED_CONTROL
        else if sub.piiTaint || containsPii s sub.ty then .error .S003_PII_LEAK
        else .ok { ir := .builtin op [sub.ir], ty := .trusted sub.ty,
                   untrustedTaint := false, piiTaint := false,
                   didSpend := sub.didSpend, usedPrivSink := true, state := sub.state }
      | .unwrapTrusted, [a] => do
        let sub ← go st a none
        match sub.ty with
        | .trusted inner => .ok (CheckOut.fromSub (.builtin op [sub.ir]) inner sub)
        | _ => .error .S001_UNTRUSTED_CONTROL
      | .untrustedLen, [a] => do
        let sub ← go st a none
        match sub.ty with
        | .untrusted .str | .untrusted .bytes =>
          .ok { ir := .builtin op [sub.ir], ty := .int, untrustedTaint := true,
                piiTaint := sub.piiTaint, didSpend := sub.didSpend,
                usedPrivSink := sub.usedPrivSink, state := sub.state }
        | _ => .error .T001_TYPE_MISMATCH
      | .sanitizeAlnum, [a] => do
        let sub ← go st a (some (.untrusted .str))
        checkAssignable s sub.ty (.untrusted .str)
        if sub.piiTaint then .error .S003_PII_LEAK
        else .ok { ir := .builtin op [sub.ir], ty := .trusted .str,
                   untrustedTaint := false, piiTaint := false,
                   didSpend := sub.didSpend, usedPrivSink := sub.usedPrivSink, state := sub.state }
      | .sanitizeIntRange, [a, loE, hiE] => do
        let sub ← go st a (some (.untrusted .int))
        checkAssignable s sub.ty (.untrusted .int)
        let lo ← go sub.state loE (some .int); checkAssignable s lo.ty .int
        let hi ← go lo.state hiE (some .int); checkAssignable s hi.ty .int
        if lo.untrustedTaint || hi.untrustedTaint then .error .S001_UNTRUSTED_CONTROL
        else if sub.piiTaint || lo.piiTaint || hi.piiTaint then .error .S003_PII_LEAK
        else .ok { ir := .builtin op [sub.ir, lo.ir, hi.ir], ty := .trusted .int,
                   untrustedTaint := false, piiTaint := false,
                   didSpend := sub.didSpend || lo.didSpend || hi.didSpend,
                   usedPrivSink := sub.usedPrivSink || lo.usedPrivSink || hi.usedPrivSink,
                   state := hi.state }
      | .redactPii, [a] => do
        let sub ← go st a none
        match sub.ty with
        | .pii _ =>
          .ok { ir := .builtin op [sub.ir], ty := .str, untrustedTaint := false, piiTaint := false,
                didSpend := sub.didSpend, usedPrivSink := sub.usedPrivSink, state := sub.state }
        | _ => .error .T001_TYPE_MISMATCH
      | .piiWrap, [a] => do
        let sub ← go st a none
        if containsPii s sub.ty || containsBudget s sub.ty then .error .T001_TYPE_MISMATCH
        else .ok { ir := .builtin op [sub.ir], ty := .pii sub.ty, untrustedTaint := sub.untrustedTaint,
                   piiTaint := true, didSpend := sub.didSpend, usedPrivSink := sub.usedPrivSink, state := sub.state }
      | .piiLen, [a] => do
        let sub ← go st a none
        match sub.ty with
        | .pii .str | .pii .bytes =>
          .ok { ir := .builtin op [sub.ir], ty := .pii .int, untrustedTaint := sub.untrustedTaint,
                piiTaint := true, didSpend := sub.didSpend, usedPrivSink := sub.usedPrivSink, state := sub.state }
        | _ => .error .T001_TYPE_MISMATCH
      | .piiEq, [a, b] => do
        let oa ← go st a none
        match oa.ty with
        | .pii inner =>
          match inner with
          | .int | .str | .bytes | .bool => do
            let ob ← go oa.state b (some oa.ty); checkAssignable s ob.ty oa.ty
            .ok { ir := .builtin op [oa.ir, ob.ir], ty := .pii .bool,
                  untrustedTaint := oa.untrustedTaint || ob.untrustedTaint, piiTaint := true,
                  didSpend := oa.didSpend || ob.didSpend, usedPrivSink := oa.usedPrivSink || ob.usedPrivSink,
                  state := ob.state }
          | _ => .error .T001_TYPE_MISMATCH
        | _ => .error .T001_TYPE_MISMATCH
      | .budgetRemaining, [a] =>
        match a with
        | .var vname =>
          match st.lookup vname with
          | none => .error .T002_UNKNOWN_VAR
          | some (idx, b) =>
            if b.ty != .budget then .error .T001_TYPE_MISMATCH
            else if st.isConsumed b.id then .error .L001_BUDGET_USE_AFTER_MOVE
            else .ok { ir := .builtin op [.var idx], ty := .int,
                       untrustedTaint := b.untrustedOrigin, piiTaint := b.piiOrigin,
                       didSpend := false, usedPrivSink := false, state := st }
        | _ => .error .T001_TYPE_MISMATCH
      | .budgetSpend, [a, b] => do
        let ob ← go st a (some .budget); checkAssignable s ob.ty .budget
        let oc ← go ob.state b (some .int); checkAssignable s oc.ty .int
        if ob.untrustedTaint || oc.untrustedTaint then .error .S001_UNTRUSTED_CONTROL
        else if ob.piiTaint || oc.piiTaint then .error .S003_PII_LEAK
        else .ok { ir := .builtin op [ob.ir, oc.ir], ty := .budget,
                   untrustedTaint := false, piiTaint := false,
                   didSpend := true, usedPrivSink := true, state := oc.state }
      | .budgetClose, [a] => do
        let o ← go st a (some .budget); checkAssignable s o.ty .budget
        .ok (CheckOut.fromSub (.builtin op [o.ir]) .int o)
      | .bytesLen, [a] => do
        let o ← go st a (some .bytes); checkAssignable s o.ty .bytes
        .ok (CheckOut.fromSub (.builtin op [o.ir]) .int o)
      | .bytesGet, [a, b] => do
        let oa ← go st a (some .bytes); checkAssignable s oa.ty .bytes
        let ob ← go oa.state b (some .int); checkAssignable s ob.ty .int
        .ok (CheckOut.fromTwo (.builtin op [oa.ir, ob.ir]) .int oa ob)
      | .bytesEq, [a, b] => do
        let oa ← go st a (some .bytes); checkAssignable s oa.ty .bytes
        let ob ← go oa.state b (some .bytes); checkAssignable s ob.ty .bytes
        .ok (CheckOut.fromTwo (.builtin op [oa.ir, ob.ir]) .bool oa ob)
      | .mapEmpty, [] =>
        match expected with
        | some (.map key el) => .ok (CheckOut.pure (.builtin op []) (.map key el) st)
        | _ => .error .T010_RESULT_TYPE_NEEDED
      | .mapLen, [a] => do
        let oa ← go st a none
        match oa.ty with
        | .map _ _ => do
          .ok (CheckOut.fromSub (.builtin op [oa.ir]) .int oa)
        | _ => .error .T001_TYPE_MISMATCH
      | .mapKeys, [a] => do
        let oa ← go st a none
        match oa.ty with
        | .map key _ => do
          .ok (CheckOut.fromSub (.builtin op [oa.ir]) (.list key.ty) oa)
        | _ => .error .T001_TYPE_MISMATCH
      | .mapContains, [a, b] => do
        let oa ← go st a none
        match oa.ty with
        | .map key _ => do
          let ob ← go oa.state b (some key.ty); checkAssignable s ob.ty key.ty
          .ok (CheckOut.fromTwo (.builtin op [oa.ir, ob.ir]) .bool oa ob)
        | _ => .error .T001_TYPE_MISMATCH
      | .mapLookup, [a, b] => do
        let oa ← go st a none
        match oa.ty with
        | .map key el => do
          let ob ← go oa.state b (some key.ty); checkAssignable s ob.ty key.ty
          .ok (CheckOut.fromTwo (.builtin op [oa.ir, ob.ir]) (.option el) oa ob)
        | _ => .error .T001_TYPE_MISMATCH
      | .mapPut, [a, b, c] => do
        let oa ← go st a none
        match oa.ty with
        | .map key el => do
          let ob ← go oa.state b (some key.ty); checkAssignable s ob.ty key.ty
          let oc ← go ob.state c (some el); checkAssignable s oc.ty el
          .ok (CheckOut.fromThree (.builtin op [oa.ir, ob.ir, oc.ir]) (.map key el) oa ob oc)
        | _ => .error .T001_TYPE_MISMATCH
      | .mapGet, [a, b, c] => do
        let oa ← go st a none
        match oa.ty with
        | .map key el => do
          let ob ← go oa.state b (some key.ty); checkAssignable s ob.ty key.ty
          let oc ← go ob.state c (some el); checkAssignable s oc.ty el
          .ok (CheckOut.fromThree (.builtin op [oa.ir, ob.ir, oc.ir]) el oa ob oc)
        | _ => .error .T001_TYPE_MISMATCH
      | .validateAlnum, [a] => do
        let sub ← go st a (some (.untrusted .str))
        checkAssignable s sub.ty (.untrusted .str)
        if sub.piiTaint then .error .S003_PII_LEAK
        else .ok { ir := .builtin op [sub.ir], ty := .option (.trusted .str),
                   untrustedTaint := false, piiTaint := false,
                   didSpend := sub.didSpend, usedPrivSink := sub.usedPrivSink, state := sub.state }
      | .validateIntRange, [a, loE, hiE] => do
        let sub ← go st a (some (.untrusted .int))
        checkAssignable s sub.ty (.untrusted .int)
        let lo ← go sub.state loE (some .int); checkAssignable s lo.ty .int
        let hi ← go lo.state hiE (some .int); checkAssignable s hi.ty .int
        if lo.untrustedTaint || hi.untrustedTaint then .error .S001_UNTRUSTED_CONTROL
        else if sub.piiTaint || lo.piiTaint || hi.piiTaint then .error .S003_PII_LEAK
        else .ok { ir := .builtin op [sub.ir, lo.ir, hi.ir], ty := .option (.trusted .int),
                   untrustedTaint := false, piiTaint := false,
                   didSpend := sub.didSpend || lo.didSpend || hi.didSpend,
                   usedPrivSink := sub.usedPrivSink || lo.usedPrivSink || hi.usedPrivSink,
                   state := hi.state }
      | _, _ => .error .T011_ARITY

def checkExpr (s : Schema) (st : CheckState) (e : Expr) (expected : Option Ty) : Except ErrCode CheckOut :=
  checkExprAux s (exprDepth e + 2) st e expected

def pushParamsAux (s : Schema) : List (String × Ty) → CheckState → List Nat → CheckState × List Nat
  | [], st, buds => (st, buds)
  | (pname, pty) :: rest, st, buds =>
    let (bid, st') := st.pushBinding s pname pty (containsUntrusted s pty) (containsPii s pty)
    let buds' := if containsBudget s pty then bid :: buds else buds
    pushParamsAux s rest st' buds'

def checkBudgetsConsumedAux (st : CheckState) : List Nat → Except ErrCode Unit
  | [] => .ok ()
  | bid :: rest =>
    if !st.isConsumed bid then .error .L002_BUDGET_LEAKED
    else checkBudgetsConsumedAux st rest

def checkBrick (s : Schema) (b : Brick) : Except ErrCode IrExpr := do
  let (st, budIds) := pushParamsAux s b.params {} []
  let out ← checkExpr s st b.body (some b.returnTy)
  checkAssignable s out.ty b.returnTy
  if out.piiTaint && !containsPii s b.returnTy then
    .error .S003_PII_LEAK
  else if out.untrustedTaint && containsTrusted s b.returnTy then
    .error .S001_UNTRUSTED_CONTROL
  else do
    checkBudgetsConsumedAux out.state budIds
    .ok out.ir

end MirageCore
