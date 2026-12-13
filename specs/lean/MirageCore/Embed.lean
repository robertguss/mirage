import MirageCore.CallAgreement

namespace MirageCore.Calls

/-- A translation together with the depth sufficient to evaluate its syntax. -/
structure Embedded {α β : Type} (R : Nat → α → β → Prop) (source : β) where
  term : α
  depth : Nat
  shared : ∀ d, depth ≤ d → R d term source

private def node {ir : IrExpr} (t : Term) (height : Nat)
    (proof : ∀ d, height ≤ d → Shared (d+1) t ir) : Embedded Shared ir :=
  ⟨t, height + 1, by
    intro d h
    cases d with
    | zero => omega
    | succ d => exact proof d (by omega)⟩

/- Each expression consumes one level. Siblings share the remaining depth,
   including all arguments, record fields and match arms. -/
mutual
  def embed : (ir : IrExpr) → Embedded Shared ir
    | .intLit n => node (.lit (.int n)) 0 fun _ _ => .int
    | .boolLit b => node (.lit (.bool b)) 0 fun _ _ => .bool
    | .bytesLit bs => node (.lit (.bytes bs)) 0 fun _ _ => .bytes
    | .strLit s => node (.lit (.str s)) 0 fun _ _ => .str
    | .enumLit name v => node (.lit (.enum name v)) 0 fun _ _ => .enumLit
    | .var i => node (.var i) 0 fun _ _ => .var
    | .optionNone => node .optionNone 0 fun _ _ => .optionNone
    | .unary op x =>
      let a := embed x
      node (.unary op a.term) a.depth fun d h => .unary op (a.shared d h)
    | .fieldAccess x name =>
      let a := embed x
      node (.fieldAccess a.term name) a.depth fun d h => .fieldAccess name (a.shared d h)
    | .optionSome x =>
      let a := embed x
      node (.optionSome a.term) a.depth fun d h => .optionSome (a.shared d h)
    | .resultOk x =>
      let a := embed x
      node (.resultOk a.term) a.depth fun d h => .resultOk (a.shared d h)
    | .resultErr x =>
      let a := embed x
      node (.resultErr a.term) a.depth fun d h => .resultErr (a.shared d h)
    | .builtin op xs =>
      let args := embedArgs xs
      node (.builtin op args.term) args.depth fun d h => .builtin op (args.shared d h)
    | .recordLit name xs =>
      let fields := embedFields xs
      node (.recordLit name fields.term) fields.depth fun d h => .recordLit name (fields.shared d h)
    | .binary op x y =>
      let a := embed x
      let b := embed y
      node (.binary op a.term b.term) (max a.depth b.depth) fun d h =>
        .binary op (a.shared d (by omega)) (b.shared d (by omega))
    | .letE x body =>
      let a := embed x
      let b := embed body
      node (.letE a.term b.term) (max a.depth b.depth) fun d h =>
        .letE (a.shared d (by omega)) (b.shared d (by omega))
    | .matchE x arms =>
      let a := embed x
      let bs := embedArms arms
      node (.matchE a.term bs.term) (max a.depth bs.depth) fun d h =>
        .matchE (a.shared d (by omega)) (bs.shared d (by omega))
    | .ifE cond yes no =>
      let c := embed cond
      let a := embed yes
      let b := embed no
      node (.ifE c.term a.term b.term) (max c.depth (max a.depth b.depth)) fun d h =>
        .ifE (c.shared d (by omega)) (a.shared d (by omega)) (b.shared d (by omega))
    | .forFold lo hi cap init step =>
      let l := embed lo
      let r := embed hi
      let a := embed init
      let b := embed step
      node (.fold l.term r.term cap a.term b.term)
          (max (max l.depth r.depth) (max a.depth b.depth)) fun d h =>
        .fold cap (l.shared d (by omega)) (r.shared d (by omega))
          (a.shared d (by omega)) (b.shared d (by omega))

  def embedArgs : (xs : List IrExpr) → Embedded SharedArgs xs
    | [] => ⟨[], 0, fun _ _ => .nil⟩
    | x :: xs =>
      let a := embed x
      let bs := embedArgs xs
      ⟨a.term :: bs.term, max a.depth bs.depth, fun d h =>
        .cons (a.shared d (by omega)) (bs.shared d (by omega))⟩

  def embedFields : (xs : List (String × IrExpr)) → Embedded SharedFields xs
    | [] => ⟨[], 0, fun _ _ => .nil⟩
    | (key, x) :: xs =>
      let a := embed x
      let bs := embedFields xs
      ⟨(key, a.term) :: bs.term, max a.depth bs.depth, fun d h =>
        .cons key (a.shared d (by omega)) (bs.shared d (by omega))⟩

  def embedArms : (xs : List (IrPat × IrExpr)) → Embedded SharedArms xs
    | [] => ⟨[], 0, fun _ _ => .nil⟩
    | (pat, x) :: xs =>
      let a := embed x
      let bs := embedArms xs
      ⟨(pat, a.term) :: bs.term, max a.depth bs.depth, fun d h =>
        .cons pat (a.shared d (by omega)) (bs.shared d (by omega))⟩
end

theorem embed_agrees (table : Table) (ir : IrExpr) (env : List Val) (d : Nat)
    (fits : (embed ir).depth ≤ d) :
    (eval table d env (embed ir).term).result = (evalIr d env ir).mapError ErrCode.toString :=
  eval_agrees table ((embed ir).shared d fits) env

theorem embed_entry_agrees (table : Table) (ir : IrExpr) (args : List Val)
    (fits : (embed ir).depth ≤ 2048) :
    (invoke (eval table 2048) ⟨args.length, [], (embed ir).term, []⟩ args).result =
      (evalBrick ir args).mapError ErrCode.toString :=
  entry_agrees table ((embed ir).shared 2048 fits) args

end MirageCore.Calls
