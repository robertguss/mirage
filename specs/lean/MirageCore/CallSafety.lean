import MirageCore.Embed

namespace MirageCore.Calls.Acyclic

/-! A type-only checker for compositions of core expressions. Its depth bound
    covers operands, reachable callees and both sets of contract clauses.
    It does not track linear use or information flow between core expressions. -/

inductive Allowed : String → Prop where
  | core {e : ErrCode} : IsRuntimeTrap e → Allowed e.toString
  | pre : Allowed "E012_REQUIRES_FAILED"
  | post : Allowed "E013_ENSURES_FAILED"

def Outcome (P : α → Prop) : Except String α → Prop
  | .ok v => P v
  | .error e => Allowed e

private theorem sequence {x : Step α} {k : α → Step β} {P : α → Prop} {Q : β → Prop}
    (first : Outcome P x.result) (rest : ∀ v, P v → Outcome Q (k v).result) :
    Outcome Q (x >>= k).result := by
  rw [bind_result]
  cases h : x.result <;> rw [h] at first
  · exact first
  · exact rest _ first

structure Signature where
  params : List (String × Ty)
  result : Ty
  depth : Nat

abbrev Signatures := List (String × Signature)

def Implements (s : Schema) (sigs : Signatures) (table : Table) : Prop :=
  ∀ {hash sig}, sigs.lookup hash = some sig →
    ∃ brick, table.lookup hash = some brick ∧
      ∀ d, sig.depth ≤ d → ∀ vs, ArgsTyped s sig.params vs →
        Outcome (fun v => ValHasTy s v sig.result) (invoke (eval table d) brick vs).result

/-- The certificate is valid in any table implementing the earlier signatures. -/
structure Checked (s : Schema) (sigs : Signatures) (st : CheckState) {α β : Type}
    (run : Go → List Val → α → Step β) (P : β → Prop) where
  term : α
  depth : Nat
  safe : SchemaWellFormed s → ∀ table, Implements s sigs table →
    ∀ d, depth ≤ d → ∀ env, EnvHasTy s st.stack env →
      Outcome P (run (eval table d) env term).result

abbrev Body (s : Schema) (sigs : Signatures) (st : CheckState) (t : Ty) :=
  Checked s sigs st (fun go => go) (fun v => ValHasTy s v t)

abbrev Args (s : Schema) (sigs : Signatures) (st : CheckState) (ps : List (String × Ty)) :=
  Checked s sigs st arguments (ArgsTyped s ps)

variable {s : Schema} {sigs : Signatures} {st : CheckState} {t : Ty}

private def coreBody {e : Expr} {out : CheckOut}
    (ok : checkExpr s st e (some t) = .ok out) (same : out.ty = t) : Body s sigs st t :=
  ⟨(embed out.ir).term, (embed out.ir).depth, by
    intro wf table _ d fits env he
    rw [embed_agrees table _ _ d fits]
    have safe := checkExprAux_type_safety wf (show checkExprAux s _ st e _ = _ from ok) he d
    rw [same] at safe
    cases h : evalIr d env out.ir <;> rw [h] at safe
    · exact Allowed.core safe
    · exact safe⟩

private def callBody {hash : String} {sig : Signature}
    (found : sigs.lookup hash = some sig) (args : Args s sigs st sig.params) :
    Body s sigs st sig.result :=
  ⟨.call hash args.term, max args.depth sig.depth + 1, by
    intro wf table active d fits env he
    obtain ⟨brick, lookup, callee⟩ := active found
    cases d with
    | zero => omega
    | succ d =>
      simp only [eval, dispatch, lookup]
      apply sequence (args.safe wf table active d (by omega) env he)
      exact callee d (by omega)⟩

private def letBody {name : String} {ty : Ty} (x : Body s sigs st ty)
    (body : Body s sigs (st.pushBinding s name ty false false).2 t) : Body s sigs st t :=
  ⟨.letE x.term body.term, max x.depth body.depth + 1, by
    intro wf table active d fits env he
    cases d with
    | zero => omega
    | succ d =>
      simp only [eval]
      apply sequence (x.safe wf table active d (by omega) env he)
      intro v hv
      exact body.safe wf table active d (by omega) _ (.cons hv he)⟩

private def branchBody (c : Body s sigs st .bool) (yes no : Body s sigs st t) :
    Body s sigs st t :=
  ⟨.ifE c.term yes.term no.term, max c.depth (max yes.depth no.depth) + 1, by
    intro wf table active d fits env he
    cases d with
    | zero => omega
    | succ d =>
      simp only [eval]
      apply sequence (c.safe wf table active d (by omega) env he)
      intro v hv
      cases hv with
      | bool =>
        rename_i b
        cases b
        · exact no.safe wf table active d (by omega) env he
        · exact yes.safe wf table active d (by omega) env he⟩

/-- The same checked step can run at every iteration. Recursion on the
    iteration count does not consume another level of call depth. -/
theorem iterations_safe {go : Go} {env : List Val} {step : Term}
    (safe : ∀ v i, ValHasTy s v t →
      Outcome (fun w => ValHasTy s w t) (go (v :: .int i :: env) step).result)
    (n : Nat) (i : Int) {acc : Val} (ha : ValHasTy s acc t) :
    Outcome (fun w => ValHasTy s w t) (iterations go env step n i acc).result := by
  induction n generalizing i acc with
  | zero => exact ha
  | succ n ih =>
    rw [iterations]
    apply sequence (safe acc i ha)
    exact fun _ hv => ih (i + 1) hv

private def stepState (s : Schema) (st : CheckState) (idx acc : String) (ty : Ty) : CheckState :=
  let withIdx := (st.pushBinding s idx .int false false).2
  (withIdx.pushBinding s acc ty false false).2

private def foldBody {idx acc : String} (lo hi : Body s sigs st .int) (cap : Int)
    (init : Body s sigs st t) (step : Body s sigs (stepState s st idx acc t) t) :
    Body s sigs st t :=
  ⟨.fold lo.term hi.term cap init.term step.term,
    max (max lo.depth hi.depth) (max init.depth step.depth) + 1, by
    intro wf table active d fits env he
    cases d with
    | zero => omega
    | succ d =>
      simp only [eval]
      apply sequence (lo.safe wf table active d (by omega) env he)
      intro l hl
      cases hl
      apply sequence (hi.safe wf table active d (by omega) env he)
      intro u hu
      cases hu
      simp only [liftCore, Val.asInt, finish, Except.mapError, Bind.bind, Step.bind]
      split
      · exact Allowed.core (e := .E008_FUEL_EXCEEDED) True.intro
      · apply sequence (init.safe wf table active d (by omega) env he)
        intro v hv
        apply iterations_safe _ _ _ hv
        intro a i ha
        exact step.safe wf table active d (by omega) _ (.cons ha (.cons .int he))⟩

private def consArg {name : String} {ps} (x : Body s sigs st t) (xs : Args s sigs st ps) :
    Args s sigs st ((name, t) :: ps) :=
  ⟨x.term :: xs.term, max x.depth xs.depth, by
    intro wf table active d fits env he
    rw [arguments]
    apply sequence (x.safe wf table active d (by omega) env he)
    intro v hv
    apply sequence (xs.safe wf table active d (by omega) env he)
    intro vs hvs
    exact ArgsTyped.cons hv hvs⟩

/-- Core blocks use the existing expression checker. Calls can be nested in
    arguments, let bindings, branches and folds, including within contracts. -/
inductive Source where
  | core (e : Expr)
  | call (hash : String) (args : List Source)
  | letE (name : String) (ty : Ty) (value body : Source)
  | ifE (cond yes no : Source)
  | fold (idx : String) (lo hi : Source) (cap : Int) (acc : String) (init step : Source)

mutual
  def checkBody (s : Schema) (sigs : Signatures) (st : CheckState) (t : Ty) :
      Source → Except String (Body s sigs st t)
    | .core e =>
      match h : checkExpr s st e (some t) with
      | .error err => .error err.toString
      | .ok out =>
        if eq : out.ty = t then .ok (coreBody h eq) else .error "T001_TYPE_MISMATCH"
    | .call hash xs => do
      match h : sigs.lookup hash with
      | none => .error "E005_CALLEE_MISSING"
      | some sig =>
        if eq : sig.result = t then
          let args ← checkArgs s sigs st sig.params xs
          pure (eq ▸ callBody h args)
        else .error "T001_TYPE_MISMATCH"
    | .letE name ty value body => do
      let x ← checkBody s sigs st ty value
      let b ← checkBody s sigs (st.pushBinding s name ty false false).2 t body
      pure (letBody (name := name) x b)
    | .fold idx lo hi cap acc init step => do
      if cap ≤ 0 || cap > LOOP_FUEL_HARD_MAX then throw "F001_LOOP_FUEL_EXCEEDED"
      if containsBudget s t then throw "L001_BUDGET_USE_AFTER_MOVE"
      let lower ← checkBody s sigs st .int lo
      let upper ← checkBody s sigs st .int hi
      let initial ← checkBody s sigs st t init
      let next ← checkBody s sigs (stepState s st idx acc t) t step
      pure (foldBody (idx := idx) (acc := acc) lower upper cap initial next)
    | .ifE c yes no => do
      let cond ← checkBody s sigs st .bool c
      let left ← checkBody s sigs st t yes
      let right ← checkBody s sigs st t no
      pure (branchBody cond left right)

  def checkArgs (s : Schema) (sigs : Signatures) (st : CheckState) :
      (ps : List (String × Ty)) → List Source → Except String (Args s sigs st ps)
    | [], [] => .ok ⟨[], 0, fun _ _ _ _ _ _ _ => ArgsTyped.nil⟩
    | (name, ty) :: ps, x :: xs => do
      let head ← checkBody s sigs st ty x
      let tail ← checkArgs s sigs st ps xs
      pure (consArg (name := name) head tail)
    | _, _ => .error "T011_ARITY"
end

abbrev Clauses (s : Schema) (sigs : Signatures) (st : CheckState) (code : String) :=
  Checked s sigs st (fun go env => clauses go env code) (fun _ => True)

private def checkClauses (s : Schema) (sigs : Signatures) (st : CheckState) {code : String}
    (reject : Allowed code) : List Source → Except String (Clauses s sigs st code)
  | [] => .ok ⟨[], 0, fun _ _ _ _ _ _ _ => True.intro⟩
  | c :: cs => do
    let x ← checkBody s sigs st .bool c
    let xs ← checkClauses s sigs st reject cs
    pure ⟨x.term :: xs.term, max x.depth xs.depth, by
      intro wf table active d fits env he
      rw [clauses]
      apply sequence (x := finish (eval table d env x.term).result)
        (P := fun v => ValHasTy s v .bool) (x.safe wf table active d (by omega) env he)
      intro v hv
      cases hv with
      | bool =>
        rename_i b
        cases b
        · exact reject
        · exact xs.safe wf table active d (by omega) env he⟩

structure Declaration where
  hash : String
  params : List (String × Ty)
  result : Ty
  pre : List Source := []
  body : Source
  post : List Source := []

/-- New callers may add definitions but must preserve all existing lookups. -/
def Extends (base table : Table) : Prop :=
  ∀ {hash brick}, base.lookup hash = some brick → table.lookup hash = some brick

structure Program (s : Schema) where
  sigs : Signatures
  table : Table
  sound : SchemaWellFormed s → ∀ table', Extends table table' → Implements s sigs table'

def empty (s : Schema) : Program s :=
  ⟨[], [], by intro _ _ _ _ _ h; cases h⟩

private theorem args_length {ps vs} (ha : ArgsTyped s ps vs) : vs.length = ps.length := by
  induction ha <;> simp_all

private def paramsState (s : Schema) (decl : Declaration) : CheckState :=
  (pushParamsAux s decl.params {} []).1

private def resultState (s : Schema) (decl : Declaration) : CheckState :=
  ((paramsState s decl).pushBinding s "result" decl.result false false).2

private def extend (p : Program s) (decl : Declaration)
    (fresh : p.table.lookup decl.hash = none)
    (pre : Clauses s p.sigs (paramsState s decl) "E012_REQUIRES_FAILED")
    (body : Body s p.sigs (paramsState s decl) decl.result)
    (post : Clauses s p.sigs (resultState s decl) "E013_ENSURES_FAILED") : Program s :=
  let sig : Signature := ⟨decl.params, decl.result, max pre.depth (max body.depth post.depth)⟩
  let brick : Definition := ⟨decl.params.length, pre.term, body.term, post.term⟩
  ⟨(decl.hash, sig) :: p.sigs, (decl.hash, brick) :: p.table, by
    intro wf table ext hash found lookup
    have prior : Implements s p.sigs table := by
      apply p.sound wf table
      intro key defn old
      apply ext
      by_cases same : key = decl.hash
      · rw [same, fresh] at old
        contradiction
      · simpa [List.lookup_cons, beq_eq_false_iff_ne.mpr same] using old
    by_cases same : hash = decl.hash
    · subst hash
      rw [List.lookup_cons_self] at lookup
      cases Option.some.inj lookup
      refine ⟨brick, ext List.lookup_cons_self, ?_⟩
      intro d fits vs ha
      change max pre.depth (max body.depth post.depth) ≤ d at fits
      have he := pushParams_typed ha {} [] (env := []) .nil
      rw [List.append_nil] at he
      have arity : vs.length = brick.arity := args_length ha
      simp only [invoke, arity, bne_self_eq_false, Bool.false_eq_true, ite_false]
      apply sequence (pre.safe wf table prior d (by omega) _ he)
      intro _ _
      apply sequence (body.safe wf table prior d (by omega) _ he)
      intro v hv
      apply sequence (post.safe wf table prior d (by omega) _ (.cons hv he))
      exact fun _ _ => hv
    · apply prior
      simpa [List.lookup_cons, beq_eq_false_iff_ne.mpr same] using lookup⟩

def add (p : Program s) (decl : Declaration) : Except String (Program s) := do
  if fresh : p.table.lookup decl.hash = none then
    let pre ← checkClauses s p.sigs (paramsState s decl) .pre decl.pre
    let body ← checkBody s p.sigs (paramsState s decl) decl.result decl.body
    let post ← checkClauses s p.sigs (resultState s decl) .post decl.post
    pure (extend p decl fresh pre body post)
  else .error "DUPLICATE_HASH"

/-- Declarations are checked in dependency order. No forward or self reference
    can resolve, including in dead branches and contract clauses. -/
def checkProgram (s : Schema) (decls : List Declaration) : Except String (Program s) :=
  decls.foldlM add (empty s)

theorem program_safe (wf : SchemaWellFormed s) (p : Program s) :
    Implements s p.sigs p.table :=
  p.sound wf _ (fun h => h)

private def Declared (p : Program s) (decl : Declaration) : Prop :=
  ∃ d, p.sigs.lookup decl.hash = some ⟨decl.params, decl.result, d⟩

private theorem add_declared {p q : Program s} {decl}
    (wf : SchemaWellFormed s) (ok : add p decl = .ok q) :
    Declared q decl ∧ ∀ other, Declared p other → Declared q other := by
  unfold add at ok
  split at ok
  · rename_i fresh
    obtain ⟨pre, _, ok⟩ := ex_bind_ok ok
    obtain ⟨body, _, ok⟩ := ex_bind_ok ok
    obtain ⟨post, _, ok⟩ := ex_bind_ok ok
    cases Except.ok.inj ok
    constructor
    · exact ⟨_, List.lookup_cons_self⟩
    · rintro other ⟨d, found⟩
      obtain ⟨_, old, _⟩ := program_safe wf p found
      have ne : other.hash ≠ decl.hash := by
        intro eq
        rw [eq, fresh] at old
        contradiction
      exact ⟨d, by simp only [extend, List.lookup_cons, beq_eq_false_iff_ne.mpr ne]; exact found⟩
  · contradiction

private theorem fold_declared {p q : Program s} {decls : List Declaration}
    (wf : SchemaWellFormed s) (ok : decls.foldlM add p = .ok q) (decl : Declaration)
    (known : Declared p decl ∨ decl ∈ decls) : Declared q decl := by
  induction decls generalizing p with
  | nil =>
    cases Except.ok.inj ok
    simpa using known
  | cons head tail ih =>
    rw [List.foldlM_cons] at ok
    obtain ⟨next, step, rest⟩ := ex_bind_ok ok
    obtain ⟨added, kept⟩ := add_declared wf step
    apply ih rest
    rw [List.mem_cons] at known
    rcases known with h | rfl | h
    · exact .inl (kept _ h)
    · exact .inl added
    · exact .inr h

/-- Every source declaration survives checking with its original parameter and
    result types. At its computed depth or higher it returns a typed value,
    a core runtime trap or a contract rejection. -/
theorem checkProgram_safe {decls p} (wf : SchemaWellFormed s)
    (ok : checkProgram s decls = .ok p) {decl} (member : decl ∈ decls) :
    ∃ depth brick, p.sigs.lookup decl.hash = some ⟨decl.params, decl.result, depth⟩ ∧
      p.table.lookup decl.hash = some brick ∧
      ∀ d, depth ≤ d → ∀ vs, ArgsTyped s decl.params vs →
        Outcome (fun v => ValHasTy s v decl.result) (invoke (eval p.table d) brick vs).result := by
  obtain ⟨depth, found⟩ := fold_declared wf ok decl (.inr member)
  obtain ⟨brick, lookup, safe⟩ := program_safe wf p found
  exact ⟨depth, brick, found, lookup, safe⟩

end MirageCore.Calls.Acyclic
