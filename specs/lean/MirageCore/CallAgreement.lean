import MirageCore.Calls
import MirageCore.TypeSafety
import MirageCore.Noninterference

namespace MirageCore.Calls

/- The depth index bounds syntax along each path, independently of charged work.
    The relation uses the same binders and arm order in both representations. -/
mutual
  inductive Shared : Nat → Term → IrExpr → Prop where
    | int : Shared (d+1) (.lit (.int n)) (.intLit n)
    | bool : Shared (d+1) (.lit (.bool b)) (.boolLit b)
    | bytes : Shared (d+1) (.lit (.bytes bs)) (.bytesLit bs)
    | str : Shared (d+1) (.lit (.str s)) (.strLit s)
    | enumLit : Shared (d+1) (.lit (.enum name v)) (.enumLit name v)
    | var : Shared (d+1) (.var i) (.var i)
    | builtin (op : BuiltinOp) : SharedArgs d xs xs' →
        Shared (d+1) (.builtin op xs) (.builtin op xs')
    | unary (op : UnOp) : Shared d x x' → Shared (d+1) (.unary op x) (.unary op x')
    | recordLit (name : String) : SharedFields d xs xs' →
        Shared (d+1) (.recordLit name xs) (.recordLit name xs')
    | fieldAccess (name : String) : Shared d x x' →
        Shared (d+1) (.fieldAccess x name) (.fieldAccess x' name)
    | binary (op : BinOp) : Shared d l l' → Shared d r r' →
        Shared (d+1) (.binary op l r) (.binary op l' r')
    | letE : Shared d x x' → Shared d b b' → Shared (d+1) (.letE x b) (.letE x' b')
    | ifE : Shared d c c' → Shared d t t' → Shared d f f' →
        Shared (d+1) (.ifE c t f) (.ifE c' t' f')
    | fold (cap : Int) : Shared d lo lo' → Shared d hi hi' → Shared d init init' →
        Shared d step step' →
        Shared (d+1) (.fold lo hi cap init step) (.forFold lo' hi' cap init' step')
    | optionSome : Shared d x x' → Shared (d+1) (.optionSome x) (.optionSome x')
    | optionNone : Shared (d+1) .optionNone .optionNone
    | resultOk : Shared d x x' → Shared (d+1) (.resultOk x) (.resultOk x')
    | resultErr : Shared d x x' → Shared (d+1) (.resultErr x) (.resultErr x')
    | matchE : Shared d x x' → SharedArms d arms arms' →
        Shared (d+1) (.matchE x arms) (.matchE x' arms')

  inductive SharedArgs : Nat → List Term → List IrExpr → Prop where
    | nil : SharedArgs d [] []
    | cons : Shared d x x' → SharedArgs d xs xs' → SharedArgs d (x :: xs) (x' :: xs')

  inductive SharedFields : Nat → List (String × Term) → List (String × IrExpr) → Prop where
    | nil : SharedFields d [] []
    | cons (name : String) : Shared d x x' → SharedFields d xs xs' →
        SharedFields d ((name, x) :: xs) ((name, x') :: xs')

  inductive SharedArms : Nat → List (IrPat × Term) → List (IrPat × IrExpr) → Prop where
    | nil : SharedArms d [] []
    | cons (p : IrPat) : Shared d x x' → SharedArms d xs xs' →
        SharedArms d ((p,x) :: xs) ((p,x') :: xs')
end

private theorem bind_core (x : Except ErrCode α) (k : α → Except ErrCode β) :
    (x >>= k).mapError ErrCode.toString =
      (x.mapError ErrCode.toString >>= fun a => (k a).mapError ErrCode.toString) := by
  cases x <;> rfl

private theorem loop_agrees (table : Table) (d : Nat) (step : Term) (ir : IrExpr)
    (ih : ∀ env, (eval table d env step).result = (evalIr d env ir).mapError ErrCode.toString)
    (env : List Val) (n : Nat) (i : Int) (acc : Val) :
    (iterations (eval table d) env step n i acc).result =
      (evalForLoopAux (evalIr d) env ir n i acc).mapError ErrCode.toString := by
  induction n generalizing i acc with
  | zero => rfl
  | succ n h => simp only [iterations, evalForLoopAux, bind_result, bind_core, ih, h]

private theorem args_agree (table : Table) (d : Nat)
    (ih : ∀ {t ir}, Shared d t ir → ∀ env, (eval table d env t).result =
      (evalIr d env ir).mapError ErrCode.toString)
    (env : List Val) {xs ys} (args : SharedArgs d xs ys) :
    (arguments (eval table d) env xs).result =
      (evalArgsAux (evalIr d) env ys).mapError ErrCode.toString := by
  induction xs generalizing ys with
  | nil => cases args; rfl
  | cons a xs rest =>
    cases args with
    | cons x tail =>
      simp only [arguments, evalArgsAux, bind_result, bind_core, ih x, rest tail]
      rfl

private theorem fields_agree (table : Table) (d : Nat)
    (ih : ∀ {t ir}, Shared d t ir → ∀ env, (eval table d env t).result =
      (evalIr d env ir).mapError ErrCode.toString)
    (env : List Val) {xs ys} (fields : SharedFields d xs ys) :
    (evalFields (eval table d) env xs).result =
      (evalFieldsAux (evalIr d) env ys).mapError ErrCode.toString := by
  induction xs generalizing ys with
  | nil => cases fields; rfl
  | cons a xs rest =>
    cases fields with
    | cons name x tail =>
      simp only [evalFields, evalFieldsAux, bind_result, bind_core, ih x, rest tail]
      rfl

private theorem arms_agree (table : Table) (d : Nat)
    (ih : ∀ {t ir}, Shared d t ir → ∀ env, (eval table d env t).result =
      (evalIr d env ir).mapError ErrCode.toString)
    (env : List Val) (v : Val) {xs ys} (arms : SharedArms d xs ys) :
    (matchArms (eval table d) env v xs).result =
      (evalMatchArmsAux (evalIr d) env v ys).mapError ErrCode.toString := by
  induction xs generalizing ys with
  | nil => cases arms; rfl
  | cons a xs rest =>
    cases arms with
    | cons p body tail =>
      have next := rest tail
      cases p <;> cases v <;> simp only [matchArms, evalMatchArmsAux, next, ih body]
      split <;> simp only [next, ih body]

theorem eval_agrees (table : Table) {d : Nat} {t : Term} {ir : IrExpr}
    (h : Shared d t ir) (env : List Val) :
    (eval table d env t).result = (evalIr d env ir).mapError ErrCode.toString := by
  induction d generalizing t ir env with
  | zero => cases h
  | succ d ih =>
    cases h with
    | int | bool | str | bytes | enumLit | var | optionNone => rfl
    | builtin op args =>
      simp only [eval, evalIr, bind_result, bind_core, args_agree table d ih _ args]
      rfl
    | unary op x =>
      cases op <;> simp only [eval, evalIr, bind_result, bind_core, ih x, liftCore] <;> rfl
    | recordLit name fields =>
      simp only [eval, evalIr, bind_result, bind_core, fields_agree table d ih _ fields]
      rfl
    | fieldAccess name x =>
      simp only [eval, evalIr, bind_result, bind_core, ih x]
      rfl
    | optionSome x | resultOk x | resultErr x =>
      simp only [eval, evalIr, bind_result, bind_core, ih x]
      rfl
    | letE x b => simp only [eval, evalIr, bind_result, bind_core, ih x, ih b]; rfl
    | matchE x arms =>
      simp only [eval, evalIr, bind_result, bind_core, ih x, arms_agree table d ih _ _ arms]
      rfl
    | ifE c t f =>
      simp only [eval, evalIr, bind_result, bind_core, apply_ite, ih c, ih t, ih f]
      rfl
    | fold cap lo hi init step =>
      simp only [eval, evalIr, bind_result, bind_core, apply_ite, ih lo, ih hi, ih init,
        loop_agrees table d _ _ (ih step), Int.min_def]
      rfl
    | binary op l r =>
      cases op <;> simp only [eval, evalIr, bind_result, bind_core, apply_ite, ih l, ih r, liftCore] <;> rfl

/-- An uncontracted entrypoint reverses arguments exactly as the core brick runner does. -/
theorem entry_agrees (table : Table) {t : Term} {ir : IrExpr}
    (h : Shared 2048 t ir) (args : List Val) :
    (invoke (eval table 2048) ⟨args.length, [], t, []⟩ args).result =
      (evalBrick ir args).mapError ErrCode.toString := by
  unfold evalBrick
  rw [← eval_agrees table h]
  simp only [invoke, bne_self_eq_false, Bool.false_eq_true, ite_false, clauses, bind_result]
  cases (eval table 2048 args.reverse t).result <;> rfl

/-- Contracts may reject a run. A successful invocation returns its body's value unchanged. -/
theorem invoke_success {go : Go} {brick : Definition} {args : List Val} {v : Val}
    (ok : (invoke go brick args).result = .ok v) :
    (go args.reverse brick.body).result = .ok v := by
  unfold invoke at ok
  split at ok
  · contradiction
  simp only [bind_result] at ok
  cases pre : (clauses go args.reverse "E012_REQUIRES_FAILED" brick.pre).result with
  | error => rw [pre] at ok; contradiction
  | ok =>
    rw [pre] at ok
    cases h : (go args.reverse brick.body).result with
    | error => rw [h] at ok; contradiction
    | ok w =>
      rw [h] at ok
      simp only [Bind.bind, Except.bind] at ok
      cases post : (clauses go (w :: args.reverse) "E013_ENSURES_FAILED" brick.post).result <;>
        rw [post] at ok <;> first | contradiction | exact ok

private theorem core_success {table : Table} {brick : Definition} {ir args v}
    (body : Shared 2048 brick.body ir)
    (ok : (invoke (eval table 2048) brick args).result = .ok v) :
    evalBrick ir args = .ok v := by
  have h := invoke_success ok
  rw [eval_agrees table body] at h
  unfold evalBrick
  cases e : evalIr 2048 args.reverse ir <;> simp [e, Except.mapError] at h ⊢
  exact h

theorem invoke_typed {table : Table} {brick : Definition} {s} {b : Brick} {ir args v}
    (wf : SchemaWellFormed s) (hc : checkBrick s b = .ok ir) (body : Shared 2048 brick.body ir)
    (ha : ArgsTyped s b.params args)
    (ok : (invoke (eval table 2048) brick args).result = .ok v) :
    ValHasTy s v b.returnTy := by
  have safe := checkBrick_type_safety wf hc ha
  rw [core_success body ok] at safe
  exact safe

theorem invoke_pii_noninterference {table : Table} {brick : Definition} {s} {b : Brick} {ir xs ys v w}
    (wf : SchemaWellFormed s) (hc : checkBrick s b = .ok ir) (body : Shared 2048 brick.body ir)
    (publicOut : containsPii s b.returnTy = false) (ha : InputsAgree s .pii b.params xs ys)
    (hx : (invoke (eval table 2048) brick xs).result = .ok v)
    (hy : (invoke (eval table 2048) brick ys).result = .ok w) : v = w :=
  checkBrick_pii_noninterference wf hc publicOut ha (core_success body hx) (core_success body hy)

theorem invoke_camel_integrity {table : Table} {brick : Definition} {s} {b : Brick} {ir xs ys v w}
    (wf : SchemaWellFormed s) (hc : checkBrick s b = .ok ir) (body : Shared 2048 brick.body ir)
    (trustedOut : containsTrusted s b.returnTy = true) (noSanitizer : ExprAllowed .camel b.body)
    (ha : InputsAgree s .camel b.params xs ys)
    (hx : (invoke (eval table 2048) brick xs).result = .ok v)
    (hy : (invoke (eval table 2048) brick ys).result = .ok w) : v = w :=
  checkBrick_camel_integrity wf hc trustedOut noSanitizer ha (core_success body hx) (core_success body hy)

end MirageCore.Calls
