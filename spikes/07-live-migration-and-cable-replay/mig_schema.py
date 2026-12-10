from __future__ import annotations

import json
import pathlib
import random
import sys
from dataclasses import dataclass

SPIKE05_DIR = pathlib.Path(__file__).resolve().parent.parent / "05-collections-modular-vopr"
if str(SPIKE05_DIR) not in sys.path:
    sys.path.insert(0, str(SPIKE05_DIR))

from col_ast import ColEnv, EnumDef, HelperSig, RecordDef, TypedBrick, parse_brick_s5
from col_check import check_brick_s5


@dataclass(frozen=True)
class MigBoxSpec:
    box_id: str
    fn_name: str
    filename: str
    params: tuple[tuple[str, str], ...]
    return_ty: str
    v2_draft: str


def build_mig_records() -> dict[str, RecordDef]:
    return {
        "AcctSplit": RecordDef("AcctSplit", (("available", "Int"), ("reserved", "Int"))),
        "StateV1": RecordDef("StateV1", (("balances", "Map<Str, Int>"), ("held_cents", "Int"), ("seen_orders", "Map<Str, Bool>"), ("platform_fees", "Int"))),
        "StateV2": RecordDef("StateV2", (("available", "Map<Str, Int>"), ("reserved", "Map<Str, Int>"), ("legacy_held_cents", "Int"), ("seen_orders", "Map<Str, Bool>"), ("platform_fees", "Int"), ("migrated_count", "Int"))),
        "OrderIn": RecordDef("OrderIn", (("order_id", "Str"), ("acct_id", "Str"), ("dest_acct", "Str"), ("amount_cents", "Int"), ("fx_rate_bps", "Int"), ("is_vip", "Bool"))),
        "OrderOut": RecordDef("OrderOut", (("status", "OrderStatus"), ("next_state", "StateV2"), ("fee_cents", "Int"), ("wire_amount_cents", "Int"), ("wire_dest", "Str"), ("emit_wire", "Bool"))),
    }


def build_mig_enums() -> dict[str, EnumDef]:
    return {
        "OrderStatus": EnumDef("OrderStatus", ("Settled", "AlreadySettled", "InvalidAmount", "InsufficientFunds")),
    }


def build_mig_env(split_brick: TypedBrick | None = None) -> ColEnv:
    helpers: dict[str, TypedBrick] = {}
    sigs: dict[str, HelperSig] = {}
    if split_brick is not None:
        helpers["migrate_account"] = split_brick
        sigs["migrate_account"] = HelperSig(
            "migrate_account",
            split_brick.params,
            split_brick.return_ty,
            split_brick.merkle_hash,
            ("(>= (AcctSplit_available $ret) 0)", "(>= (AcctSplit_reserved $ret) 0)", "(= (+ (AcctSplit_available $ret) (AcctSplit_reserved $ret)) $old_bal)"),
            "Pure account split: available >= 0, reserved >= 0, available + reserved == old_bal",
        )
    return ColEnv(build_mig_records(), build_mig_enums(), helpers, sigs)


DRAFT_MIGRATE_ACCOUNT = """brick migrate_account(old_bal: Int) -> AcctSplit {
  if (old_bal >= 10000) {
    let avail = (old_bal * 90) / 100;
    let res = (old_bal * 10) / 100;
    AcctSplit { available: avail, reserved: res }
  } else {
    AcctSplit { available: old_bal, reserved: 0 }
  }
}"""

DRAFT_MIGRATE_STATE = """brick migrate_state(old: StateV1, keys: List<Str>, empty_int_map: Map<Str, Int>, empty_bool_map: Map<Str, Bool>) -> StateV2 {
  let n = list_len(keys);
  let avail_map = for i in 0..n with m = empty_int_map {
    let k = list_get(keys, i);
    let bal = map_get_or(old.balances, k, 0);
    let sp = migrate_account(bal);
    map_put(m, k, sp.available)
  };
  let res_map = for i in 0..n with m = empty_int_map {
    let k = list_get(keys, i);
    let bal = map_get_or(old.balances, k, 0);
    let sp = migrate_account(bal);
    map_put(m, k, sp.reserved)
  };
  StateV2 {
    available: avail_map,
    reserved: res_map,
    legacy_held_cents: 0,
    seen_orders: empty_bool_map,
    platform_fees: old.platform_fees,
    migrated_count: n
  }
}"""

DRAFT_ORDER_V2 = """brick order_step_v2(state: StateV2, req: OrderIn) -> OrderOut {
  if (req.amount_cents <= 0 or req.fx_rate_bps <= 0) {
    OrderOut { status: OrderStatus::InvalidAmount, next_state: state, fee_cents: 0, wire_amount_cents: 0, wire_dest: "", emit_wire: false }
  } else {
    let usd_equiv = (req.amount_cents * req.fx_rate_bps) / 10000;
    let bal = map_get_or(state.available, req.acct_id, 0);
    if (bal < usd_equiv) {
      OrderOut { status: OrderStatus::InsufficientFunds, next_state: state, fee_cents: 0, wire_amount_cents: 0, wire_dest: "", emit_wire: false }
    } else if (map_contains(state.seen_orders, req.order_id)) {
      OrderOut { status: OrderStatus::AlreadySettled, next_state: state, fee_cents: 0, wire_amount_cents: 0, wire_dest: "", emit_wire: false }
    } else {
      let fee = if (req.is_vip) {
        0
      } else {
        let raw = (usd_equiv * 200) / 10000;
        let lo = if (raw < 50) { 50 } else { raw };
        if (lo > usd_equiv) { usd_equiv } else { lo }
      };
      let wire_amt = usd_equiv - fee;
      let a2 = map_put(state.available, req.acct_id, bal - usd_equiv);
      let s2 = map_put(state.seen_orders, req.order_id, true);
      let st2 = StateV2 {
        available: a2,
        reserved: state.reserved,
        legacy_held_cents: state.legacy_held_cents,
        seen_orders: s2,
        platform_fees: state.platform_fees + fee,
        migrated_count: state.migrated_count
      };
      OrderOut { status: OrderStatus::Settled, next_state: st2, fee_cents: fee, wire_amount_cents: wire_amt, wire_dest: req.dest_acct, emit_wire: true }
    }
  }
}"""


def get_mig_specs() -> dict[str, MigBoxSpec]:
    specs = (
        MigBoxSpec("migrate_account", "migrate_account", "migrate_account.brick", (("old_bal", "Int"),), "AcctSplit", DRAFT_MIGRATE_ACCOUNT),
        MigBoxSpec("migrate_state", "migrate_state", "migrate_state.brick", (("old", "StateV1"), ("keys", "List<Str>"), ("empty_int_map", "Map<Str, Int>"), ("empty_bool_map", "Map<Str, Bool>")), "StateV2", DRAFT_MIGRATE_STATE),
        MigBoxSpec("order_step_v2", "order_step_v2", "order_step_v2.brick", (("state", "StateV2"), ("req", "OrderIn")), "OrderOut", DRAFT_ORDER_V2),
    )
    return {s.box_id: s for s in specs}


def render_mig_schema(box_id: str | None = None) -> str:
    recs = build_mig_records()
    enums = build_mig_enums()
    if box_id == "migrate_account":
        rkeys: tuple[str, ...] = ("AcctSplit",)
        ekeys: tuple[str, ...] = ()
        builtins: tuple[str, ...] = ()
    elif box_id == "migrate_state":
        rkeys = ("AcctSplit", "StateV1", "StateV2")
        ekeys = ()
        builtins = (
            "migrate_account(old_bal: Int) -> AcctSplit [Z3-proved helper]",
            "list_len(xs: List<Str>) -> Int",
            "list_get(xs: List<Str>, idx: Int) -> Str",
            "map_get_or(m: Map<K, V>, k: K, default: V) -> V",
            "map_put(m: Map<K, V>, k: K, v: V) -> Map<K, V>",
        )
    elif box_id == "order_step_v2":
        rkeys = ("StateV2", "OrderIn", "OrderOut")
        ekeys = ("OrderStatus",)
        builtins = (
            "map_contains(m: Map<K, V>, k: K) -> Bool",
            "map_get_or(m: Map<K, V>, k: K, default: V) -> V",
            "map_put(m: Map<K, V>, k: K, v: V) -> Map<K, V>",
        )
    else:
        rkeys = tuple(recs.keys())
        ekeys = tuple(enums.keys())
        builtins = (
            "migrate_account(old_bal: Int) -> AcctSplit [Z3-proved helper]",
            "list_len(xs) -> Int",
            "list_get(xs, idx) -> T",
            "map_contains(m, k) -> Bool",
            "map_get_or(m, k, default) -> V",
            "map_put(m, k, v) -> Map<K, V>",
        )
    lines = [f"enum {k} {{ {', '.join(enums[k].variants)} }}" for k in ekeys]
    for k in rkeys:
        fs = ", ".join(f"{fn}: {ft}" for fn, ft in recs[k].fields)
        lines.append(f"record {k} {{ {fs} }}")
    for b in builtins:
        lines.append(f"builtin {b}")
    return "\n".join(lines) + "\n"


def compile_mig_pipeline(sources: dict[str, str]) -> tuple[dict[str, TypedBrick], ColEnv]:
    specs = get_mig_specs()
    env0 = build_mig_env()
    ma = check_brick_s5(parse_brick_s5(sources["migrate_account"]), specs["migrate_account"].fn_name, specs["migrate_account"].params, specs["migrate_account"].return_ty, env0)
    env1 = build_mig_env(ma)
    ms = check_brick_s5(parse_brick_s5(sources["migrate_state"]), specs["migrate_state"].fn_name, specs["migrate_state"].params, specs["migrate_state"].return_ty, env1)
    os2 = check_brick_s5(parse_brick_s5(sources["order_step_v2"]), specs["order_step_v2"].fn_name, specs["order_step_v2"].params, specs["order_step_v2"].return_ty, env1)
    return ({"migrate_account": ma, "migrate_state": ms, "order_step_v2": os2}, env1)


def seed_live_v1_disk_world(world_dir: pathlib.Path, num_accounts: int = 200, num_orders: int = 60) -> dict[str, object]:
    world_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(202607)
    balances: dict[str, int] = {}
    for i in range(num_accounts):
        if i % 4 == 0:
            balances[f"acct_{i:03d}"] = rng.randint(2500, 9999)
        else:
            balances[f"acct_{i:03d}"] = rng.randint(10001, 45007)
    seen_orders = {f"hist_ord_{i:03d}": True for i in range(40)}
    snap_v1 = {
        "version": "v1",
        "balances": balances,
        "held_cents": 45000,
        "seen_orders": seen_orders,
        "platform_fees": 12500,
    }
    recorded_events: list[dict[str, object]] = []
    cable_log: list[dict[str, object]] = []
    fx_rates = {"USD": 10000, "EUR": 10850, "GBP": 12600}
    for i in range(num_orders):
        oid = f"rec_ord_{i:03d}"
        acct = f"acct_{(i * 3) % num_accounts:03d}"
        dest = f"merchant_{i % 15:02d}"
        cur = ("USD", "EUR", "GBP")[i % 3]
        fx = fx_rates[cur]
        amt = rng.choice((1500, 3000, 4505, 8000))
        vip = (i % 5 == 0)
        usd_eq = (amt * fx) // 10000
        v1_fee = max(50, (usd_eq * 200) // 10000)
        if v1_fee > usd_eq:
            v1_fee = usd_eq
        recorded_events.append({"order_id": oid, "acct_id": acct, "dest_acct": dest, "amount_cents": amt, "currency": cur, "fx_rate_bps": fx, "is_vip": vip})
        cable_log.append({"cable": "fx_quote", "order_id": oid, "req": {"currency": cur}, "resp": {"fx_rate_bps": fx}})
        cable_log.append({"cable": "bank_wire", "order_id": oid, "v1_wire_amount": usd_eq - v1_fee, "v1_fee": v1_fee, "dest_acct": dest, "is_vip": vip})
    (world_dir / "snapshot_v1.json").write_text(json.dumps(snap_v1, indent=2) + "\n", encoding="utf-8")
    with (world_dir / "cable_log.jsonl").open("w", encoding="utf-8") as fh:
        for c in cable_log:
            fh.write(json.dumps(c, sort_keys=True) + "\n")
    with (world_dir / "wal.jsonl").open("w", encoding="utf-8") as fh:
        fh.write(json.dumps({"seq": 1, "op": "INIT_V1", "accounts": num_accounts, "held_cents": 45000, "platform_fees": 12500}, sort_keys=True) + "\n")
        for idx, ev in enumerate(recorded_events, start=2):
            fh.write(json.dumps({"seq": idx, "op": "ORDER_EVENT", "payload": ev}, sort_keys=True) + "\n")
    return {"snapshot_v1": snap_v1, "recorded_events": recorded_events, "cable_log": cable_log}
