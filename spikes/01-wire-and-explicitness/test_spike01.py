from __future__ import annotations

import ast
import json
import sys
import tokenize
from io import BytesIO
from pathlib import Path

from guides import CELL_IDS, get_guide
from mirage_s1 import run_hidden_tests, verify_source
from tasks import get_all_tasks

SPIKE_DIR = Path(__file__).resolve().parent

REF_TASK2_R1_E2 = """brick withdraw(balance: Int, amount: Int, vip: Bool) -> Result<WithdrawOut, EscrowErr>
%bad = le amount 0
if %bad
  %e1 = enum EscrowErr.InvalidAmount
  %r1 = err %e1
  yield %r1
else
  %small = le amount 10000
  %free = or vip %small
  %fee = if %free
    yield 0
  else
    %mid = le amount 100000
    if %mid
      %a2 = mul amount 2
      %raw = div %a2 100
      %below = lt %raw 50
      if %below
        yield 50
      else
        yield %raw
      end
    else
      %raw2 = div amount 100
      %above = gt %raw2 25000
      if %above
        yield 25000
      else
        yield %raw2
      end
    end
  end
  %total = add amount %fee
  %over = gt %total balance
  if %over
    %e2 = enum EscrowErr.InsufficientFunds
    %r2 = err %e2
    yield %r2
  else
    %nb = sub balance %total
    %out = record WithdrawOut { new_balance: %nb, fee: %fee, net_payout: amount }
    %okv = ok %out
    yield %okv
  end
end
"""

REF_TASK2_R1_E1 = """brick withdraw(balance: Int, amount: Int, vip: Bool) -> Result<WithdrawOut, EscrowErr>
%bad: Bool = le amount 0
if<Result<WithdrawOut, EscrowErr>> %bad
  %e1: EscrowErr = enum EscrowErr.InvalidAmount
  %r1: Result<WithdrawOut, EscrowErr> = err<Result<WithdrawOut, EscrowErr>> %e1
  yield %r1
else
  %small: Bool = le amount 10000
  %free: Bool = or vip %small
  %fee: Int = if<Int> %free
    yield 0
  else
    %mid: Bool = le amount 100000
    if<Int> %mid
      %a2: Int = mul amount 2
      %raw: Int = div %a2 100
      %below: Bool = lt %raw 50
      if<Int> %below
        yield 50
      else
        yield %raw
      end
    else
      %raw2: Int = div amount 100
      %above: Bool = gt %raw2 25000
      if<Int> %above
        yield 25000
      else
        yield %raw2
      end
    end
  end
  %total: Int = add amount %fee
  %over: Bool = gt %total balance
  if<Result<WithdrawOut, EscrowErr>> %over
    %e2: EscrowErr = enum EscrowErr.InsufficientFunds
    %r2: Result<WithdrawOut, EscrowErr> = err<Result<WithdrawOut, EscrowErr>> %e2
    yield %r2
  else
    %nb: Int = sub balance %total
    %out: WithdrawOut = record WithdrawOut { new_balance: %nb, fee: %fee, net_payout: amount }
    %okv: Result<WithdrawOut, EscrowErr> = ok<Result<WithdrawOut, EscrowErr>> %out
    yield %okv
  end
end
"""

REF_TASK2_R2_E2 = """(brick withdraw ((balance Int) (amount Int) (vip Bool)) (Result WithdrawOut EscrowErr)
  (if (le amount 0)
    (err (enum EscrowErr InvalidAmount))
    (let ((fee (if (or vip (le amount 10000))
                 0
                 (if (le amount 100000)
                   (let ((raw (div (mul amount 2) 100)))
                     (if (lt raw 50) 50 raw))
                   (let ((raw (div amount 100)))
                     (if (gt raw 25000) 25000 raw)))))
          (total (add amount fee)))
      (if (gt total balance)
        (err (enum EscrowErr InsufficientFunds))
        (ok (record WithdrawOut (new_balance (sub balance total)) (fee fee) (net_payout amount)))))))
"""

REF_TASK2_R2_E1 = """(brick withdraw ((balance Int) (amount Int) (vip Bool)) (Result WithdrawOut EscrowErr)
  (if (Result WithdrawOut EscrowErr) (le amount 0)
    (err (Result WithdrawOut EscrowErr) (enum EscrowErr InvalidAmount))
    (let ((fee Int (if Int (or vip (le amount 10000))
                     0
                     (if Int (le amount 100000)
                       (let ((raw Int (div (mul amount 2) 100)))
                         (if Int (lt raw 50) 50 raw))
                       (let ((raw Int (div amount 100)))
                         (if Int (gt raw 25000) 25000 raw)))))
          (total Int (add amount fee)))
      (if (Result WithdrawOut EscrowErr) (gt total balance)
        (err (Result WithdrawOut EscrowErr) (enum EscrowErr InsufficientFunds))
        (ok (Result WithdrawOut EscrowErr) (record WithdrawOut (new_balance (sub balance total)) (fee fee) (net_payout amount)))))))
"""

REF_TASK2_R3_E2 = json.dumps(
    {
        "brick": "withdraw",
        "params": [["balance", "Int"], ["amount", "Int"], ["vip", "Bool"]],
        "returns": "Result<WithdrawOut, EscrowErr>",
        "body": {
            "op": "if",
            "cond": {"op": "le", "a": {"var": "amount"}, "b": {"int": 0}},
            "then": {"op": "err", "val": {"op": "enum", "name": "EscrowErr", "variant": "InvalidAmount"}},
            "else": {
                "op": "let",
                "binds": [
                    [
                        "fee",
                        {
                            "op": "if",
                            "cond": {"op": "or", "a": {"var": "vip"}, "b": {"op": "le", "a": {"var": "amount"}, "b": {"int": 10000}}},
                            "then": {"int": 0},
                            "else": {
                                "op": "if",
                                "cond": {"op": "le", "a": {"var": "amount"}, "b": {"int": 100000}},
                                "then": {
                                    "op": "let",
                                    "binds": [["raw", {"op": "div", "a": {"op": "mul", "a": {"var": "amount"}, "b": {"int": 2}}, "b": {"int": 100}}]],
                                    "in": {"op": "if", "cond": {"op": "lt", "a": {"var": "raw"}, "b": {"int": 50}}, "then": {"int": 50}, "else": {"var": "raw"}},
                                },
                                "else": {
                                    "op": "let",
                                    "binds": [["raw", {"op": "div", "a": {"var": "amount"}, "b": {"int": 100}}]],
                                    "in": {"op": "if", "cond": {"op": "gt", "a": {"var": "raw"}, "b": {"int": 25000}}, "then": {"int": 25000}, "else": {"var": "raw"}},
                                },
                            },
                        },
                    ],
                    ["total", {"op": "add", "a": {"var": "amount"}, "b": {"var": "fee"}}],
                ],
                "in": {
                    "op": "if",
                    "cond": {"op": "gt", "a": {"var": "total"}, "b": {"var": "balance"}},
                    "then": {"op": "err", "val": {"op": "enum", "name": "EscrowErr", "variant": "InsufficientFunds"}},
                    "else": {
                        "op": "ok",
                        "val": {
                            "op": "record",
                            "name": "WithdrawOut",
                            "fields": {
                                "new_balance": {"op": "sub", "a": {"var": "balance"}, "b": {"var": "total"}},
                                "fee": {"var": "fee"},
                                "net_payout": {"var": "amount"},
                            },
                        },
                    },
                },
            },
        },
    }
)

REF_TASK2_R3_E1 = json.dumps(
    {
        "brick": "withdraw",
        "params": [["balance", "Int"], ["amount", "Int"], ["vip", "Bool"]],
        "returns": "Result<WithdrawOut, EscrowErr>",
        "body": {
            "op": "if",
            "ty": "Result<WithdrawOut, EscrowErr>",
            "cond": {"op": "le", "a": {"var": "amount"}, "b": {"int": 0}},
            "then": {"op": "err", "ty": "Result<WithdrawOut, EscrowErr>", "val": {"op": "enum", "name": "EscrowErr", "variant": "InvalidAmount"}},
            "else": {
                "op": "let",
                "binds": [
                    [
                        "fee",
                        "Int",
                        {
                            "op": "if",
                            "ty": "Int",
                            "cond": {"op": "or", "a": {"var": "vip"}, "b": {"op": "le", "a": {"var": "amount"}, "b": {"int": 10000}}},
                            "then": {"int": 0},
                            "else": {
                                "op": "if",
                                "ty": "Int",
                                "cond": {"op": "le", "a": {"var": "amount"}, "b": {"int": 100000}},
                                "then": {
                                    "op": "let",
                                    "binds": [["raw", "Int", {"op": "div", "a": {"op": "mul", "a": {"var": "amount"}, "b": {"int": 2}}, "b": {"int": 100}}]],
                                    "in": {"op": "if", "ty": "Int", "cond": {"op": "lt", "a": {"var": "raw"}, "b": {"int": 50}}, "then": {"int": 50}, "else": {"var": "raw"}},
                                },
                                "else": {
                                    "op": "let",
                                    "binds": [["raw", "Int", {"op": "div", "a": {"var": "amount"}, "b": {"int": 100}}]],
                                    "in": {"op": "if", "ty": "Int", "cond": {"op": "gt", "a": {"var": "raw"}, "b": {"int": 25000}}, "then": {"int": 25000}, "else": {"var": "raw"}},
                                },
                            },
                        },
                    ],
                    ["total", "Int", {"op": "add", "a": {"var": "amount"}, "b": {"var": "fee"}}],
                ],
                "in": {
                    "op": "if",
                    "ty": "Result<WithdrawOut, EscrowErr>",
                    "cond": {"op": "gt", "a": {"var": "total"}, "b": {"var": "balance"}},
                    "then": {"op": "err", "ty": "Result<WithdrawOut, EscrowErr>", "val": {"op": "enum", "name": "EscrowErr", "variant": "InsufficientFunds"}},
                    "else": {
                        "op": "ok",
                        "ty": "Result<WithdrawOut, EscrowErr>",
                        "val": {
                            "op": "record",
                            "name": "WithdrawOut",
                            "fields": {
                                "new_balance": {"op": "sub", "a": {"var": "balance"}, "b": {"var": "total"}},
                                "fee": {"var": "fee"},
                                "net_payout": {"var": "amount"},
                            },
                        },
                    },
                },
            },
        },
    }
)

REF_TASK2_R4_E2 = """brick withdraw(balance: Int, amount: Int, vip: Bool) -> Result<WithdrawOut, EscrowErr> {
  if (amount <= 0) {
    Err(EscrowErr::InvalidAmount)
  } else {
    let fee = if (vip or amount <= 10000) {
      0
    } else if (amount <= 100000) {
      let raw = (amount * 2) / 100;
      if (raw < 50) { 50 } else { raw }
    } else {
      let raw = amount / 100;
      if (raw > 25000) { 25000 } else { raw }
    };
    let total = amount + fee;
    if (total > balance) {
      Err(EscrowErr::InsufficientFunds)
    } else {
      Ok(WithdrawOut { new_balance: balance - total, fee: fee, net_payout: amount })
    }
  }
}
"""

REF_TASK2_R4_E1 = """brick withdraw(balance: Int, amount: Int, vip: Bool) -> Result<WithdrawOut, EscrowErr> {
  if<Result<WithdrawOut, EscrowErr>> (amount <= 0) {
    Err<Result<WithdrawOut, EscrowErr>>(EscrowErr::InvalidAmount)
  } else {
    let fee: Int = if<Int> (vip or amount <= 10000) {
      0
    } else if<Int> (amount <= 100000) {
      let raw: Int = (amount * 2) / 100;
      if<Int> (raw < 50) { 50 } else { raw }
    } else {
      let raw: Int = amount / 100;
      if<Int> (raw > 25000) { 25000 } else { raw }
    };
    let total: Int = amount + fee;
    if<Result<WithdrawOut, EscrowErr>> (total > balance) {
      Err<Result<WithdrawOut, EscrowErr>>(EscrowErr::InsufficientFunds)
    } else {
      Ok<Result<WithdrawOut, EscrowErr>>(WithdrawOut { new_balance: balance - total, fee: fee, net_payout: amount })
    }
  }
}
"""

REF_TASK1_R4_E2 = """brick parse_header(buf: Bytes, max_payload: Int) -> Result<Frame, ParseErr> {
  if (byte_len(buf) < 8) {
    Err(ParseErr::Truncated)
  } else {
    let b0 = byte_get(buf, 0);
    let b1 = byte_get(buf, 1);
    if (b0 != 77 or b1 != 82) {
      Err(ParseErr::BadMagic)
    } else {
      let ver = byte_get(buf, 2);
      if (ver != 1 and ver != 2) {
        Err(ParseErr::BadVersion)
      } else {
        let flg = byte_get(buf, 3);
        if (flg > 15) {
          Err(ParseErr::BadFlags)
        } else {
          let b4 = byte_get(buf, 4);
          let b5 = byte_get(buf, 5);
          let b6 = byte_get(buf, 6);
          let b7 = byte_get(buf, 7);
          let plen = b4 * 256 + b5;
          let csum = b6 * 256 + b7;
          let expected = (b0 + b1 + ver + flg + b4 + b5) % 65536;
          if (csum != expected) {
            Err(ParseErr::BadChecksum)
          } else if (plen > max_payload) {
            Err(ParseErr::PayloadTooLarge)
          } else if (byte_len(buf) < 8 + plen) {
            Err(ParseErr::Truncated)
          } else {
            Ok(Frame { version: ver, flags: flg, payload_len: plen, checksum: csum })
          }
        }
      }
    }
  }
}
"""

REF_TASK3_R4_E2 = """brick step_bucket(state: Bucket, now: Int, cost: Int, capacity: Int, refill_per_tick: Int) -> Result<StepOut, LimiterErr> {
  if (now < state.last_tick) {
    Err(LimiterErr::ClockRegression)
  } else if (cost <= 0) {
    Err(LimiterErr::InvalidCost)
  } else if (cost > capacity) {
    Err(LimiterErr::CostExceedsCapacity)
  } else {
    let dt = now - state.last_tick;
    let refilled = if (refill_per_tick == 0) {
      state.tokens
    } else if (dt >= capacity) {
      capacity
    } else {
      let cand = state.tokens + dt * refill_per_tick;
      if (cand > capacity) { capacity } else { cand }
    };
    if (refilled >= cost) {
      Ok(StepOut { allowed: true, next: Bucket { tokens: refilled - cost, last_tick: now }, wait_ticks: 0 })
    } else {
      let shortfall = cost - refilled;
      let wait = if (refill_per_tick == 0) {
        -1
      } else {
        (shortfall + refill_per_tick - 1) / refill_per_tick
      };
      Ok(StepOut { allowed: false, next: Bucket { tokens: refilled, last_tick: now }, wait_ticks: wait })
    }
  }
}
"""


def assert_tigerstyle_compliance() -> None:
    for pyfile in sorted(SPIKE_DIR.glob("*.py")):
        raw = pyfile.read_bytes()
        for tok in tokenize.tokenize(BytesIO(raw).readline):
            if tok.type == tokenize.COMMENT:
                raise AssertionError(f"Comment found in {pyfile.name}:{tok.start[0]}")
        tree = ast.parse(raw.decode("utf-8"), filename=pyfile.name)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                span = (node.end_lineno or node.lineno) - node.lineno + 1
                if span > 70:
                    raise AssertionError(f"Function {pyfile.name}:{node.name} has {span} lines (>70)")


def test_all_eight_cells_and_merkle_parity() -> None:
    tasks = get_all_tasks()
    t2 = tasks["task2"]
    samples = {
        "r1_e1": REF_TASK2_R1_E1,
        "r1_e2": REF_TASK2_R1_E2,
        "r2_e1": REF_TASK2_R2_E1,
        "r2_e2": REF_TASK2_R2_E2,
        "r3_e1": REF_TASK2_R3_E1,
        "r3_e2": REF_TASK2_R3_E2,
        "r4_e1": REF_TASK2_R4_E1,
        "r4_e2": REF_TASK2_R4_E2,
    }
    hashes: dict[str, str] = {}
    for cell, src in samples.items():
        assert len(get_guide(cell)) > 400
        res, typed = verify_source(cell, t2, src)
        assert res["ok"], f"{cell} failed: {res}"
        assert typed is not None
        ht = run_hidden_tests(typed, t2)
        assert ht["all_passed"], f"{cell} hidden tests failed: {ht}"
        hashes[cell] = str(res["canonical_hash"])
    assert hashes["r1_e1"] == hashes["r1_e2"]
    assert hashes["r2_e1"] == hashes["r2_e2"]
    assert hashes["r3_e1"] == hashes["r3_e2"]
    assert hashes["r4_e1"] == hashes["r4_e2"]
    assert hashes["r2_e2"] == hashes["r3_e2"] == hashes["r4_e2"]


def test_task1_and_task3_references() -> None:
    tasks = get_all_tasks()
    for tid, src in [("task1", REF_TASK1_R4_E2), ("task3", REF_TASK3_R4_E2)]:
        res, typed = verify_source("r4_e2", tasks[tid], src)
        assert res["ok"], f"{tid} failed: {res}"
        assert typed is not None
        ht = run_hidden_tests(typed, tasks[tid])
        assert ht["all_passed"], f"{tid} hidden failed: {ht}"


def test_negative_z3_and_explicitness_ablations() -> None:
    tasks = get_all_tasks()
    bad_oob = REF_TASK1_R4_E2.replace("byte_len(buf) < 8", "byte_len(buf) < 4", 1)
    r_oob, _ = verify_source("r4_e2", tasks["task1"], bad_oob)
    assert (not r_oob["ok"]) and r_oob["code"] == "Z002_SAFETY_FAIL", f"Expected OOB catch: {r_oob}"
    bad_conserve = REF_TASK2_R4_E2.replace("balance - total", "balance - amount", 1)
    r_con, _ = verify_source("r4_e2", tasks["task2"], bad_conserve)
    assert (not r_con["ok"]) and r_con["code"] == "Z003_CONTRACT_FAIL", f"Expected conservation catch: {r_con}"
    bad_ovf = REF_TASK3_R4_E2.replace("else if (dt >= capacity) {\n      capacity\n    } ", "", 1)
    r_ovf, _ = verify_source("r4_e2", tasks["task3"], bad_ovf)
    assert (not r_ovf["ok"]) and r_ovf["code"] == "Z002_SAFETY_FAIL", f"Expected overflow catch: {r_ovf}"
    r_miss_e1, _ = verify_source("r4_e1", tasks["task2"], REF_TASK2_R4_E2)
    assert (not r_miss_e1["ok"]) and r_miss_e1["code"] == "T002_MISSING_EXPLICIT_TYPE", f"Expected E1 catch: {r_miss_e1}"
    r_extra_e2, _ = verify_source("r4_e2", tasks["task2"], REF_TASK2_R4_E1)
    assert (not r_extra_e2["ok"]) and r_extra_e2["code"] == "T003_UNEXPECTED_TYPE", f"Expected E2 catch: {r_extra_e2}"


def main() -> int:
    assert_tigerstyle_compliance()
    test_all_eight_cells_and_merkle_parity()
    test_task1_and_task3_references()
    test_negative_z3_and_explicitness_ablations()
    print(json.dumps({"ok": True, "cells_verified": len(CELL_IDS), "negative_ablations": 5, "tigerstyle": True}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
