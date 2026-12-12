import MirageCore.Eval
import MirageCore.CallFuel

namespace MirageCore.Calls

open CallFuel

/-- A fragment of decoded brick IR. Variables are de Bruijn indices. -/
inductive Term where
  | lit (value : Val)
  | var (idx : Nat)
  | binary (op : BinOp) (left right : Term)
  | letE (value body : Term)
  | ifE (cond yes no : Term)
  | fold (lo hi : Term) (cap : Int) (init step : Term)
  | optionSome (inner : Term)
  | optionNone
  | resultOk (inner : Term)
  | resultErr (inner : Term)
  | matchE (scrutinee : Term) (arms : List (IrPat × Term))
  | call (hash : String) (args : List Term)

structure Definition where
  arity : Nat
  pre : List Term
  body : Term
  post : List Term

abbrev Table := List (String × Definition)

def succeeded : Except String α → Bool
  | .ok _ => true
  | .error _ => false

/-- Every computation produces evidence that the trace stops at its first error. -/
structure Step (α : Type) where
  result : Except String α
  trace : Trace
  agrees : (exact trace).2 = succeeded result

def finish (r : Except String α) (cost := 0) : Step α :=
  ⟨r, .work cost (succeeded r), rfl⟩

def Step.bind (x : Step α) (next : α → Step β) : Step β :=
  match x with
  | ⟨.error e, t, h⟩ => ⟨.error e, t, h⟩
  | ⟨.ok v, t, h⟩ =>
    let y := next v
    ⟨y.result, .seq t y.trace, by
      change (exact t).2 = true at h
      simp [exact, h, y.agrees]⟩

instance : Monad Step where
  pure v := finish (.ok v)
  bind := Step.bind

def liftCore (r : Except ErrCode α) : Step α :=
  finish (r.mapError ErrCode.toString)

def child (x : Step α) : Step α :=
  ⟨x.result, .call x.trace, x.agrees⟩

def failWith (code : String) : Step α := finish (.error code)

abbrev Go := List Val → Term → Step Val

def arguments (go : Go) (env : List Val) : List Term → Step (List Val)
  | [] => pure []
  | a :: rest => do
    let v ← go env a
    let vs ← arguments go env rest
    pure (v :: vs)

def clauses (go : Go) (env : List Val) (error : String) : List Term → Step Unit
  | [] => pure ()
  | term :: rest => do
    let v ← finish (go env term).result
    if ← liftCore v.asBool then clauses go env error rest else failWith error

def invoke (go : Go) (brick : Definition) (values : List Val) : Step Val := do
  if values.length != brick.arity then return ← failWith "T011_ARITY"
  let env := values.reverse
  clauses go env "E012_REQUIRES_FAILED" brick.pre
  let result ← go env brick.body
  clauses go (result :: env) "E013_ENSURES_FAILED" brick.post
  pure result

def dispatch (go : Go) (table : Table) (env : List Val) (hash : String) (args : List Term) :
    Step Val := do
  let values ← arguments go env args
  match table.lookup hash with
  | none => failWith "E005_CALLEE_MISSING"
  | some brick => child (invoke go brick values)

def matchArms (go : Go) (env : List Val) (sv : Val) : List (IrPat × Term) → Step Val
  | [] => failWith "E007_MATCH_FAIL"
  | (pat, body) :: rest =>
    match pat, sv with
    | .enumVariant _ v1, .enum _ v2 => if v1 == v2 then go env body else matchArms go env sv rest
    | .ok, .resultOk inner | .err, .resultErr inner | .some, .optionSome inner =>
      go (inner :: env) body
    | .none, .optionNone => go env body
    | _, _ => matchArms go env sv rest

def iterations (go : Go) (env : List Val) (step : Term) : Nat → Int → Val → Step Val
  | 0, _, acc => pure acc
  | n+1, i, acc => do
    let next ← go (acc :: .int i :: env) step
    iterations go env step n (i+1) next

/-- Depth bounds recursion in this model. Only visits to IR nodes charge body fuel. -/
def eval (table : Table) : Nat → Go
  | 0 => fun _ _ => failWith "MODEL_DEPTH"
  | depth+1 => fun env term => do
    finish (.ok ()) 1
    let go := eval table depth
    match term with
    | .lit v => pure v
    | .var i => liftCore (evalIr 1 env (.var i))
    | .letE value body => go ((← go env value) :: env) body
    | .ifE cond yes no =>
      let b ← liftCore (← go env cond).asBool
      go env (if b then yes else no)
    | .binary op left right =>
      let l ← go env left
      match op with
      | .and =>
        if !(← liftCore l.asBool) then pure (.bool false)
        else pure (.bool (← liftCore (← go env right).asBool))
      | .or =>
        if ← liftCore l.asBool then pure (.bool true)
        else pure (.bool (← liftCore (← go env right).asBool))
      | _ =>
        let r ← go env right
        liftCore (evalIr 2 [r, l] (.binary op (.var 1) (.var 0)))
    | .optionSome e => pure (.optionSome (← go env e))
    | .optionNone => pure .optionNone
    | .resultOk e => pure (.resultOk (← go env e))
    | .resultErr e => pure (.resultErr (← go env e))
    | .matchE scr arms => matchArms go env (← go env scr) arms
    | .call hash args => dispatch go table env hash args
    | .fold lo hi cap init step =>
      let start ← liftCore (← go env lo).asInt
      let stop ← liftCore (← go env hi).asInt
      if stop < start || stop - start > min cap LOOP_FUEL_HARD_MAX then
        failWith "E008_FUEL_EXCEEDED"
      else iterations go env step (stop - start).toNat start (← go env init)

theorem meter_agrees (x : Step α) (initial : Nat) :
    run x.trace initial = (min maxFuel (initial + (exact x.trace).1), succeeded x.result) := by
  rw [run_eq_exact, x.agrees]

/-- An error at any position makes the remaining arguments irrelevant, even for fuel. -/
theorem arguments_stop (go : Go) (env : List Val) (before after : List Term)
    (a : Term) (e : String) (h : (go env a).result = .error e) :
    arguments go env (before ++ a :: after) = arguments go env (before ++ [a]) := by
  induction before with
  | nil =>
    simp only [List.nil_append, arguments]
    cases hx : go env a with
    | mk r t ok =>
      rw [hx] at h
      change r = _ at h
      subst r
      rfl
  | cons b rest ih => simp only [List.cons_append, arguments, ih]

theorem argument_failure (go : Go) (table : Table) (env : List Val) (hash : String)
    (args : List Term) (e : String) (h : (arguments go env args).result = .error e) :
    (dispatch go table env hash args).result = .error e ∧
    (dispatch go table env hash args).trace = (arguments go env args).trace := by
  unfold dispatch
  cases hx : arguments go env args with
  | mk r t ok =>
    rw [hx] at h
    change r = _ at h
    subst r
    exact ⟨rfl, rfl⟩

theorem resolved_callee (go : Go) (table : Table) (env : List Val) (hash : String)
    (args : List Term) (vs : List Val) (h : (arguments go env args).result = .ok vs)
    (brick : Definition) (found : table.lookup hash = some brick) :
    (dispatch go table env hash args).result = (invoke go brick vs).result ∧
    (exact (dispatch go table env hash args).trace).1 =
      (exact (arguments go env args).trace).1 + (exact (invoke go brick vs).trace).1 := by
  unfold dispatch
  cases hx : arguments go env args with
  | mk r t ok =>
    rw [hx] at h
    change r = _ at h
    subst r
    change (exact t).2 = true at ok
    simp [found, Bind.bind, Step.bind, child, exact, ok]

theorem missing_callee (go : Go) (table : Table) (env : List Val) (hash : String)
    (args : List Term) (vs : List Val) (h : (arguments go env args).result = .ok vs)
    (absent : table.lookup hash = none) :
    (dispatch go table env hash args).result = .error "E005_CALLEE_MISSING" ∧
    (exact (dispatch go table env hash args).trace).1 = (exact (arguments go env args).trace).1 := by
  unfold dispatch
  cases hx : arguments go env args with
  | mk r t ok =>
    rw [hx] at h
    change r = _ at h
    subst r
    change (exact t).2 = true at ok
    simp [absent, Bind.bind, Step.bind, failWith, finish, exact, ok]

def cost (x : Step α) := (exact x.trace).1

private theorem cost_bind (x : Step α) (k : α → Step β) :
    cost (x >>= k) = cost x + match x.result with
      | .ok a => cost (k a)
      | .error _ => 0 := by
  cases x with
  | mk r t h =>
    cases r with
    | error => rfl
    | ok =>
      change (exact t).2 = true at h
      simp [cost, Bind.bind, Step.bind, exact, h]

theorem clauses_free (go : Go) (env : List Val) (code : String) (terms : List Term) :
    cost (clauses go env code terms) = 0 := by
  induction terms with
  | nil => rfl
  | cons t ts ih =>
    rw [clauses, cost_bind]
    cases (go env t).result with
    | error => rfl
    | ok v =>
      simp only [cost_bind, liftCore, finish]
      cases v.asBool with
      | error => rfl
      | ok b =>
        cases b
        · rfl
        · simpa [cost, Bind.bind, Step.bind, exact, succeeded, Except.mapError] using ih

/-- Clause calls may abort an invocation. Only a started body contributes fuel. -/
theorem invoke_cost (go : Go) (brick : Definition) (args : List Val) :
    cost (invoke go brick args) =
      if args.length != brick.arity then 0
      else match (clauses go args.reverse "E012_REQUIRES_FAILED" brick.pre).result with
        | .error _ => 0
        | .ok _ => cost (go args.reverse brick.body) := by
  unfold invoke
  split
  · rfl
  · simp only [cost_bind, clauses_free, Nat.zero_add]
    cases (clauses go args.reverse "E012_REQUIRES_FAILED" brick.pre).result with
    | error => rfl
    | ok =>
      cases (go args.reverse brick.body).result with
      | error => rfl
      | ok v =>
        simp only
        cases (clauses go (v :: args.reverse) "E013_ENSURES_FAILED" brick.post).result <;> rfl

end MirageCore.Calls
