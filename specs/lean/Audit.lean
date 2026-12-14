import MirageCore
import Lean

-- Keep the published result names in the build contract.
#check MirageCore.pii_cannot_assign_non_pii
#check MirageCore.camel_untrusted_cannot_assign_trusted
#check MirageCore.camel_trust_literal_rejects_untrusted
#check MirageCore.camel_budget_spend_rejects_untrusted
#check MirageCore.camel_sanitize_int_range_rejects_untrusted_bounds
#check MirageCore.camel_validate_int_range_rejects_untrusted_bounds
#check MirageCore.pii_direct_eq_rejected
#check MirageCore.camel_for_control_isolation
#check MirageCore.budget_no_use_after_move
#check MirageCore.budget_let_rejects_unconsumed
#check MirageCore.budget_spend_conservation
#check MirageCore.budget_spend_rejects_overspend
#check MirageCore.budget_spend_rejects_negative
#check MirageCore.guard_desugar_eval_equiv
#check MirageCore.checked_i64_neg_min_overflows
#check MirageCore.checked_i64_div_min_neg1_overflows
#check MirageCore.checked_div_rem_zero
#check MirageCore.checked_div_rem_overflow
#check MirageCore.checked_div_rem_int64
#check MirageCore.checked_div_rem_spec
#check MirageCore.smt_quotient_eq_tdiv
#check MirageCore.checked_div_rem_smt
#check MirageCore.CallFuel.run_eq_exact
#check MirageCore.Calls.meter_agrees
#check MirageCore.Calls.eval_agrees
#check MirageCore.Calls.entry_agrees
#check MirageCore.Calls.embed_agrees
#check MirageCore.Calls.embed_entry_agrees
#check MirageCore.Calls.clauses_free
#check MirageCore.Calls.invoke_cost
#check MirageCore.Calls.invoke_success
#check MirageCore.Calls.invoke_typed
#check MirageCore.Calls.Acyclic.iterations_safe
#check MirageCore.Calls.Acyclic.program_safe
#check MirageCore.Calls.Acyclic.checkProgram_safe
#check MirageCore.Calls.invoke_pii_noninterference
#check MirageCore.Calls.invoke_camel_integrity
#check MirageCore.Calls.builtin_argument_failure
#check MirageCore.Calls.builtin_cost
#check MirageCore.builtinNames_complete
#check MirageCore.builtinNames_unique
#check MirageCore.builtinOps_unique
#check MirageCore.mapInsert_mem
#check MirageCore.mapInsert_lookup
#check MirageCore.mapInsert_other
#check MirageCore.mapInsert_ordered
#check MirageCore.mapInsert_length
#check MirageCore.map_keys_typed_order
#check MirageCore.map_keys_lookup
#check MirageCore.decode_int_key
#check MirageCore.map_put_lookup
#check MirageCore.map_put_get_other
#check MirageCore.map_put_size
#check MirageCore.bytes_len
#check MirageCore.bytes_eq
#check MirageCore.bytes_get_bounds
#check MirageCore.bytes_get_value
#check MirageCore.bytes_get_range
#check MirageCore.Calls.arguments_stop
#check MirageCore.Calls.fields_stop
#check MirageCore.Calls.fields_complete
#check MirageCore.Calls.record_cost
#check MirageCore.Calls.unary_cost
#check MirageCore.Calls.field_access_cost
#check MirageCore.Calls.argument_failure
#check MirageCore.Calls.resolved_callee
#check MirageCore.Calls.missing_callee
#check MirageCore.alpha_rename_let_var_ir_identical
#check MirageCore.pii_noninterference_tini
#check MirageCore.camel_dynamic_integrity_tini
#check MirageCore.checkExprAux_sound
#check MirageCore.checkExprAux_stack_eq
#check MirageCore.checkExprAux_type_safety
#check MirageCore.checkExprAux_pii_noninterference
#check MirageCore.checkExprAux_camel_integrity
#check MirageCore.checkBrick_type_safety
#check MirageCore.checkBrick_pii_noninterference
#check MirageCore.checkBrick_camel_integrity

open Lean in
run_cmd do
  let env ← getEnv
  let mut count : Nat := 0
  for (name, info) in env.constants do
    let some idx := env.getModuleIdxFor? name | continue
    unless (`MirageCore).isPrefixOf env.header.moduleNames[idx.toNat]! do continue
    if info.isAxiom then throwError "Unexpected axiom {name}"
    unless info.isTheorem do continue
    for ax in ← collectAxioms name do
      unless #[`propext, `Classical.choice, `Quot.sound].contains ax do
        throwError "{name} depends on unapproved axiom {ax}"
    count := count + 1
  logInfo m!"Checked axiom dependencies of {count} MirageCore theorems (including generated lemmas)"

-- Check that sibling arguments, fields and arms reuse the same depth budget.
open MirageCore MirageCore.Calls in
#guard
  let ir := IrExpr.matchE (.optionSome (.intLit 5)) [
    (.none, .intLit 0),
    (.some, .fieldAccess (.recordLit "Range" [
      ("first", .intLit 0), ("last", .builtin .intClamp [.var 0, .intLit 1, .intLit 4])]) "last")]
  let body := embed ir
  body.depth == 5 &&
    (match (eval [] 4 [] body.term).result with | .error "MODEL_DEPTH" => true | _ => false) &&
    (match (eval [] 5 [] body.term).result with | .ok (.int 4) => true | _ => false)

namespace AcyclicTests
open MirageCore MirageCore.Calls MirageCore.Calls.Acyclic

private def inc : Declaration :=
  { hash := "inc", params := [("n", .int)], result := .int
    body := .core (.binary .add (.var "n") (.intLit 1)) }

private def entry (body : Source) : Declaration :=
  { hash := "entry", params := [], result := .int, body }

-- Two nested calls each add a level to the depth-two core expression.
#guard
  let main := entry (.call "inc" [.call "inc" [.core (.intLit 40)]])
  match checkProgram {} [inc, main] with
  | .ok p =>
    match p.sigs.lookup "entry", p.table.lookup "entry" with
    | some sig, some brick =>
      let run := fun d => (invoke (Calls.eval p.table d) brick []).result
      sig.depth == 4 &&
        (match run 3 with | .error "MODEL_DEPTH" => true | _ => false) &&
        (match run 4 with | .ok (.int 42) => true | _ => false)
    | _, _ => false
  | _ => false

private def rejects (code : String) (decls : List Declaration) : Bool :=
  match checkProgram {} decls with
  | .error e => e == code
  | .ok _ => false

#guard rejects "DUPLICATE_HASH" [inc, inc]
#guard rejects "E005_CALLEE_MISSING" [entry (.call "entry" [])]
#guard rejects "E005_CALLEE_MISSING" [entry (.call "inc" [.core (.intLit 0)]), inc]
#guard rejects "E005_CALLEE_MISSING" [entry (.ifE (.core (.boolLit true))
  (.core (.intLit 1)) (.call "missing" []))]
#guard rejects "T011_ARITY" [inc, entry (.call "inc" [])]
#guard rejects "T011_ARITY" [inc, entry (.call "inc" [.core (.intLit 0), .core (.intLit 1)])]
#guard rejects "T001_TYPE_MISMATCH" [inc, entry (.call "inc" [.core (.boolLit true)])]
#guard rejects "T001_TYPE_MISMATCH" [inc, { entry (.call "inc" [.core (.intLit 0)]) with result := .bool }]
#guard rejects "T001_TYPE_MISMATCH" [inc, { entry (.core (.intLit 0)) with
  pre := [.call "inc" [.core (.intLit 1)]] }]
#guard rejects "T001_TYPE_MISMATCH" [{ inc with post := [.core (.var "result")] }]

private def loop (cap : Int) (step : Source) : Declaration :=
  entry (.fold "i" (.core (.intLit 0)) (.core (.intLit 2)) cap "acc" (.core (.intLit 0)) step)

#guard rejects "F001_LOOP_FUEL_EXCEEDED" [loop 0 (.core (.var "acc"))]
#guard rejects "F001_LOOP_FUEL_EXCEEDED" [loop (LOOP_FUEL_HARD_MAX + 1) (.core (.var "acc"))]
#guard rejects "T001_TYPE_MISMATCH" [loop 2 (.core (.boolLit false))]
#guard rejects "E005_CALLEE_MISSING" [loop 2 (.call "entry" [])]

end AcyclicTests
