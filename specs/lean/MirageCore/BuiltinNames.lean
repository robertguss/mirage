import MirageCore.Syntax

namespace MirageCore

/-- Shared wire names for the source and decoded call oracles. -/
def builtinNames : List (String × BuiltinOp) := [
  ("map_empty", .mapEmpty),
  ("map_len", .mapLen),
  ("map_keys", .mapKeys),
  ("map_contains", .mapContains),
  ("map_lookup", .mapLookup),
  ("map_put", .mapPut),
  ("map_get", .mapGet),
  ("bytes_len", .bytesLen),
  ("bytes_get", .bytesGet),
  ("bytes_eq", .bytesEq),
  ("str_len", .strLen),
  ("str_eq", .strEq),
  ("str_concat", .strConcat),
  ("str_contains", .strContains),
  ("str_starts_with", .strStartsWith),
  ("str_ends_with", .strEndsWith),
  ("int_min", .intMin),
  ("int_max", .intMax),
  ("int_clamp", .intClamp),
  ("option_is_some", .optionIsSome),
  ("option_unwrap_or", .optionUnwrapOr),
  ("list_empty", .listEmpty),
  ("list_len", .listLen),
  ("list_get", .listGet),
  ("list_get_opt", .listGetOpt),
  ("list_push", .listPush),
  ("list_contains", .listContains),
  ("trust_literal", .trustLiteral),
  ("unwrap_trusted", .unwrapTrusted),
  ("untrusted_len", .untrustedLen),
  ("sanitize_alnum", .sanitizeAlnum),
  ("sanitize_int_range", .sanitizeIntRange),
  ("validate_alnum", .validateAlnum),
  ("validate_int_range", .validateIntRange),
  ("redact_pii", .redactPii),
  ("pii_wrap", .piiWrap),
  ("pii_len", .piiLen),
  ("pii_eq", .piiEq),
  ("budget_remaining", .budgetRemaining),
  ("budget_spend", .budgetSpend),
  ("budget_close", .budgetClose)
]

def parseBuiltinOp (s : String) : Except String BuiltinOp :=
  match builtinNames.lookup s with
  | some op => .ok op
  | none => .error s!"unknown builtin: {s}"

theorem builtinNames_complete (op : BuiltinOp) :
    (builtinNames.map Prod.snd).contains op = true := by
  cases op <;> decide

theorem builtinNames_unique : (builtinNames.map Prod.fst).Nodup := by decide

theorem builtinOps_unique : (builtinNames.map Prod.snd).Nodup := by decide

end MirageCore
