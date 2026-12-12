import MirageCore.Eval
import MirageCore.CallFuel

namespace MirageCore.Calls

open CallFuel

/-- A fragment of decoded brick IR. Variables are de Bruijn indices. -/
inductive Term where
  | lit (value : Val)
  | var (idx : Nat)
  | unary (op : UnOp) (operand : Term)
  | recordLit (name : String) (fields : List (String × Term))
  | fieldAccess (base : Term) (field : String)
  | binary (op : BinOp) (left right : Term)
  | letE (value body : Term)
  | ifE (cond yes no : Term)
  | fold (lo hi : Term) (cap : Int) (init step : Term)
  | optionSome (inner : Term)
  | optionNone
  | resultOk (inner : Term)
  | resultErr (inner : Term)
  | matchE (scrutinee : Term) (arms : List (IrPat × Term))
  | builtin (op : BuiltinOp) (args : List Term)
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

theorem bind_result (x : Step α) (k : α → Step β) :
    (x >>= k).result = (x.result >>= fun a => (k a).result) := by
  cases x with | mk r _ _ => cases r <;> rfl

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

/-- Rust charges collection work only after the operation returns successfully. -/
def collectionWork : BuiltinOp → List Val → Nat
  | .mapPut, .map xs :: _ | .mapKeys, .map xs :: _ => xs.length + 1
  | .mapContains, _ | .mapGet, _ | .mapLookup, _ => 2
  | .mapEmpty, _ | .mapLen, _ => 1
  | .listPush, .list xs :: _ | .listContains, .list xs :: _ => xs.length + 1
  | .listEmpty, _ | .listLen, _ | .listGet, _ | .listGetOpt, _ => 1
  | _, _ => 0

def builtinStep (op : BuiltinOp) (vs : List Val) : Step Val :=
  let result := (evalBuiltin op vs).mapError ErrCode.toString
  finish result (if succeeded result then collectionWork op vs else 0)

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

/-- Evaluate in decoded field order, stopping at the first error. -/
def evalFields (go : Go) (env : List Val) : List (String × Term) → Step (List (String × Val))
  | [] => pure []
  | (name, term) :: rest => do
    let v ← go env term
    let fields ← evalFields go env rest
    pure ((name, v) :: fields)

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

/-- Depth bounds recursion in this model. Body fuel counts visited nodes and successful collection work. -/
def eval (table : Table) : Nat → Go
  | 0 => fun _ _ => failWith "MODEL_DEPTH"
  | depth+1 => fun env term => do
    finish (.ok ()) 1
    let go := eval table depth
    match term with
    | .lit v => pure v
    | .var i => liftCore (evalIr 1 env (.var i))
    | .unary op operand =>
      let v ← go env operand
      liftCore (evalIr 2 [v] (.unary op (.var 0)))
    | .recordLit name fields => pure (.record name (← evalFields go env fields))
    | .fieldAccess base field =>
      let v ← go env base
      liftCore (evalIr 2 [v] (.fieldAccess (.var 0) field))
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
    | .builtin op args => builtinStep op (← arguments go env args)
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

theorem fields_stop (go : Go) (env : List Val) (before after : List (String × Term))
    (name : String) (x : Term) (e : String) (h : (go env x).result = .error e) :
    evalFields go env (before ++ (name, x) :: after) = evalFields go env (before ++ [(name, x)]) := by
  induction before with
  | nil =>
    simp only [List.nil_append, evalFields]
    cases hx : go env x with
    | mk r t ok =>
      rw [hx] at h
      change r = _ at h
      subst r
      rfl
  | cons field rest ih =>
    cases field
    simp only [List.cons_append, evalFields, ih]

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

theorem builtin_argument_failure (table : Table) (d : Nat) (env : List Val)
    (op : BuiltinOp) (args : List Term) (e : String)
    (h : (arguments (eval table d) env args).result = .error e) :
    (eval table (d+1) env (.builtin op args)).result = .error e ∧
    cost (eval table (d+1) env (.builtin op args)) =
      1 + cost (arguments (eval table d) env args) := by
  rw [eval]
  simp only [bind_result, cost_bind, h]
  exact ⟨rfl, rfl⟩

theorem builtin_cost (table : Table) (d : Nat) (env : List Val)
    (op : BuiltinOp) (args : List Term) (vs : List Val)
    (h : (arguments (eval table d) env args).result = .ok vs) :
    cost (eval table (d+1) env (.builtin op args)) =
      1 + (cost (arguments (eval table d) env args) +
        match evalBuiltin op vs with
        | .ok _ => collectionWork op vs
        | .error _ => 0) := by
  rw [eval]
  simp only [cost_bind, h, builtinStep]
  cases evalBuiltin op vs <;> rfl

/-- A successful construction preserves all names in order and pays for every field. -/
theorem fields_complete (go : Go) (env : List Val) (xs : List (String × Term))
    (ys : List (String × Val)) (h : (evalFields go env xs).result = .ok ys) :
    ys.map Prod.fst = xs.map Prod.fst ∧
    cost (evalFields go env xs) = (xs.map fun p => cost (go env p.2)).sum := by
  induction xs generalizing ys with
  | nil =>
    change Except.ok [] = Except.ok ys at h
    cases h
    exact ⟨rfl, rfl⟩
  | cons field rest ih =>
    obtain ⟨name, x⟩ := field
    rw [evalFields] at h ⊢
    simp only [bind_result] at h
    simp only [cost_bind]
    cases hx : (go env x).result with
    | error => rw [hx] at h; contradiction
    | ok v =>
      rw [hx] at h
      cases hr : (evalFields go env rest).result with
      | error => rw [hr] at h; contradiction
      | ok vs =>
        rw [hr] at h
        change Except.ok ((name, v) :: vs) = Except.ok ys at h
        cases h
        obtain ⟨names, total⟩ := ih vs hr
        simp only [List.map_cons, List.sum_cons, names, total, true_and]
        rfl

theorem unary_cost (table : Table) (d : Nat) (env : List Val) (op : UnOp) (x : Term) :
    cost (eval table (d+1) env (.unary op x)) = 1 + cost (eval table d env x) := by
  rw [eval]
  simp only [cost_bind, finish]
  cases (eval table d env x).result <;> rfl

theorem record_cost (table : Table) (d : Nat) (env : List Val) (name : String)
    (xs : List (String × Term)) :
    cost (eval table (d+1) env (.recordLit name xs)) =
      1 + cost (evalFields (eval table d) env xs) := by
  rw [eval]
  simp only [cost_bind, finish]
  cases (evalFields (eval table d) env xs).result <;> rfl

theorem field_access_cost (table : Table) (d : Nat) (env : List Val) (base : Term) (name : String) :
    cost (eval table (d+1) env (.fieldAccess base name)) =
      1 + cost (eval table d env base) := by
  rw [eval]
  simp only [cost_bind, finish]
  cases (eval table d env base).result <;> rfl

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
