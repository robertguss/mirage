from __future__ import annotations

from dataclasses import dataclass

from ir import EnumDef, RecordDef, TypeEnv


@dataclass(frozen=True)
class TaskSpec:
    task_id: str
    brick_name: str
    params: tuple[tuple[str, str], ...]
    return_ty: str
    tenv: TypeEnv
    preconditions_smt: tuple[str, ...]
    postconditions_smt: tuple[tuple[str, str], ...]
    hidden_cases: tuple[tuple[dict[str, object], object], ...]
    prompt_md: str


def make_rec(name: str, **fields: object) -> dict[str, object]:
    return {"__record__": name, **fields}


def make_enum(name: str, variant: str) -> dict[str, object]:
    return {"__enum__": name, "variant": variant}


def make_ok(val: object) -> dict[str, object]:
    return {"__result__": "Ok", "val": val}


def make_err(val: object) -> dict[str, object]:
    return {"__result__": "Err", "val": val}


def build_frame_bytes(magic0: int, magic1: int, ver: int, flags: int, plen: int, extra: int, bad_csum: int = 0) -> bytes:
    hi_len = (plen >> 8) & 0xFF
    lo_len = plen & 0xFF
    csum = (magic0 + magic1 + ver + flags + hi_len + lo_len + bad_csum) % 65536
    hdr = bytes([magic0, magic1, ver, flags, hi_len, lo_len, (csum >> 8) & 0xFF, csum & 0xFF])
    return hdr + (b"\xAA" * extra)


def build_task1_cases() -> tuple[tuple[dict[str, object], object], ...]:
    f0 = build_frame_bytes(77, 82, 1, 0, 0, 0)
    f1 = build_frame_bytes(77, 82, 2, 15, 4, 4)
    f2 = build_frame_bytes(77, 82, 1, 7, 258, 300)
    f_bad_magic = build_frame_bytes(77, 83, 1, 0, 0, 0)
    f_bad_ver0 = build_frame_bytes(77, 82, 0, 0, 0, 0)
    f_bad_ver3 = build_frame_bytes(77, 82, 3, 0, 0, 0)
    f_bad_flags = build_frame_bytes(77, 82, 1, 16, 0, 0)
    f_bad_flags2 = build_frame_bytes(77, 82, 2, 255, 0, 0)
    f_bad_csum = build_frame_bytes(77, 82, 1, 3, 2, 2, bad_csum=1)
    f_too_big = build_frame_bytes(77, 82, 1, 0, 100, 100)
    f_trunc_body = build_frame_bytes(77, 82, 1, 0, 10, 9)
    return (
        ({"buf": b"", "max_payload": 100}, make_err(make_enum("ParseErr", "Truncated"))),
        ({"buf": b"MR\x01\x00\x00\x00\x00", "max_payload": 100}, make_err(make_enum("ParseErr", "Truncated"))),
        ({"buf": f_bad_magic, "max_payload": 100}, make_err(make_enum("ParseErr", "BadMagic"))),
        ({"buf": f_bad_ver0, "max_payload": 100}, make_err(make_enum("ParseErr", "BadVersion"))),
        ({"buf": f_bad_ver3, "max_payload": 100}, make_err(make_enum("ParseErr", "BadVersion"))),
        ({"buf": f_bad_flags, "max_payload": 100}, make_err(make_enum("ParseErr", "BadFlags"))),
        ({"buf": f_bad_flags2, "max_payload": 100}, make_err(make_enum("ParseErr", "BadFlags"))),
        ({"buf": f_bad_csum, "max_payload": 100}, make_err(make_enum("ParseErr", "BadChecksum"))),
        ({"buf": f_too_big, "max_payload": 99}, make_err(make_enum("ParseErr", "PayloadTooLarge"))),
        ({"buf": f_trunc_body, "max_payload": 100}, make_err(make_enum("ParseErr", "Truncated"))),
        ({"buf": f0, "max_payload": 0}, make_ok(make_rec("Frame", version=1, flags=0, payload_len=0, checksum=160))),
        ({"buf": f1, "max_payload": 4}, make_ok(make_rec("Frame", version=2, flags=15, payload_len=4, checksum=180))),
        ({"buf": f2, "max_payload": 300}, make_ok(make_rec("Frame", version=1, flags=7, payload_len=258, checksum=170))),
    )


def build_task1() -> TaskSpec:
    tenv = TypeEnv(
        records={
            "Frame": RecordDef("Frame", (("version", "Int"), ("flags", "Int"), ("payload_len", "Int"), ("checksum", "Int"))),
        },
        enums={
            "ParseErr": EnumDef("ParseErr", ("Truncated", "BadMagic", "BadVersion", "BadFlags", "BadChecksum", "PayloadTooLarge")),
        },
    )
    pre = (
        "(>= max_payload 0)",
        "(<= max_payload 65535)",
        "(>= (byte_len buf) 0)",
        "(<= (byte_len buf) 1000000)",
    )
    post = (
        ("header_len_min_8", "(=> res_is_ok (>= (byte_len buf) 8))"),
        ("payload_within_max", "(=> res_is_ok (and (>= (Frame_payload_len res_ok) 0) (<= (Frame_payload_len res_ok) max_payload)))"),
        ("buffer_covers_payload", "(=> res_is_ok (>= (byte_len buf) (+ 8 (Frame_payload_len res_ok))))"),
        ("valid_version", "(=> res_is_ok (or (= (Frame_version res_ok) 1) (= (Frame_version res_ok) 2)))"),
        ("valid_flags", "(=> res_is_ok (and (>= (Frame_flags res_ok) 0) (<= (Frame_flags res_ok) 15)))"),
        (
            "valid_checksum",
            "(=> res_is_ok (= (Frame_checksum res_ok) (mod (+ (select buf 0) (select buf 1) (select buf 2) (select buf 3) (select buf 4) (select buf 5)) 65536)))",
        ),
    )
    prompt = (
        "### Task 1: `parse_header`\n"
        "- **Brick name:** `parse_header`\n"
        "- **Params:** `buf` (`Bytes`), `max_payload` (`Int`)\n"
        "- **Returns:** `Result` of `Frame` / `ParseErr`\n"
        "- **Record `Frame`:** fields `version` (`Int`), `flags` (`Int`), `payload_len` (`Int`), `checksum` (`Int`)\n"
        "- **Enum `ParseErr`:** variants `Truncated`, `BadMagic`, `BadVersion`, `BadFlags`, `BadChecksum`, `PayloadTooLarge`\n"
        "- **Preconditions:** `0 <= max_payload <= 65535`, `0 <= byte_len(buf) <= 1000000`.\n"
        "- **Rules (check in this exact order; use the syntax in `GUIDE.md`):**\n"
        "  1. If `byte_len(buf) < 8`, return error `Truncated`.\n"
        "  2. Magic bytes: if byte `0` != `77` OR byte `1` != `82`, return error `BadMagic`.\n"
        "  3. `version` = byte `2`: if `version != 1` AND `version != 2`, return error `BadVersion`.\n"
        "  4. `flags` = byte `3`: if `flags > 15`, return error `BadFlags`.\n"
        "  5. `payload_len` = `byte[4] * 256 + byte[5]`.\n"
        "  6. `checksum` = `byte[6] * 256 + byte[7]`. Expected checksum is `(b0 + b1 + b2 + b3 + b4 + b5) mod 65536`. If `checksum != expected`, return error `BadChecksum`.\n"
        "  7. If `payload_len > max_payload`, return error `PayloadTooLarge`.\n"
        "  8. If `byte_len(buf) < 8 + payload_len`, return error `Truncated`.\n"
        "  9. Otherwise return ok `Frame` with `version`, `flags`, `payload_len`, `checksum`.\n"
    )
    return TaskSpec("task1", "parse_header", (("buf", "Bytes"), ("max_payload", "Int")), "Result<Frame, ParseErr>", tenv, pre, post, build_task1_cases(), prompt)


def build_task2() -> TaskSpec:
    tenv = TypeEnv(
        records={
            "WithdrawOut": RecordDef("WithdrawOut", (("new_balance", "Int"), ("fee", "Int"), ("net_payout", "Int"))),
        },
        enums={
            "EscrowErr": EnumDef("EscrowErr", ("InvalidAmount", "InsufficientFunds")),
        },
    )
    pre = (
        "(>= balance 0)",
        "(<= balance 1000000000000)",
        "(>= amount (- 1000000000000))",
        "(<= amount 1000000000000)",
    )
    post = (
        ("non_neg_balance", "(=> res_is_ok (>= (WithdrawOut_new_balance res_ok) 0))"),
        ("non_neg_fee", "(=> res_is_ok (>= (WithdrawOut_fee res_ok) 0))"),
        ("net_payout_exact", "(=> res_is_ok (= (WithdrawOut_net_payout res_ok) amount))"),
        ("money_conserved", "(=> res_is_ok (= (+ (WithdrawOut_new_balance res_ok) (WithdrawOut_fee res_ok) (WithdrawOut_net_payout res_ok)) balance))"),
        ("vip_zero_fee", "(=> (and res_is_ok vip) (= (WithdrawOut_fee res_ok) 0))"),
    )
    cases = (
        ({"balance": 50000, "amount": 0, "vip": False}, make_err(make_enum("EscrowErr", "InvalidAmount"))),
        ({"balance": 50000, "amount": -100, "vip": True}, make_err(make_enum("EscrowErr", "InvalidAmount"))),
        ({"balance": 10000, "amount": 10000, "vip": False}, make_ok(make_rec("WithdrawOut", new_balance=0, fee=0, net_payout=10000))),
        ({"balance": 10000, "amount": 10001, "vip": False}, make_err(make_enum("EscrowErr", "InsufficientFunds"))),
        ({"balance": 20000, "amount": 10001, "vip": False}, make_ok(make_rec("WithdrawOut", new_balance=9799, fee=200, net_payout=10001))),
        ({"balance": 20000, "amount": 10001, "vip": True}, make_ok(make_rec("WithdrawOut", new_balance=9999, fee=0, net_payout=10001))),
        ({"balance": 120000, "amount": 100000, "vip": False}, make_ok(make_rec("WithdrawOut", new_balance=18000, fee=2000, net_payout=100000))),
        ({"balance": 120000, "amount": 100001, "vip": False}, make_ok(make_rec("WithdrawOut", new_balance=18999, fee=1000, net_payout=100001))),
        ({"balance": 101000, "amount": 100001, "vip": False}, make_err(make_enum("EscrowErr", "InsufficientFunds"))),
        ({"balance": 3000000, "amount": 2500000, "vip": False}, make_ok(make_rec("WithdrawOut", new_balance=475000, fee=25000, net_payout=2500000))),
        ({"balance": 6000000, "amount": 5000000, "vip": False}, make_ok(make_rec("WithdrawOut", new_balance=975000, fee=25000, net_payout=5000000))),
        ({"balance": 5000000, "amount": 5000000, "vip": True}, make_ok(make_rec("WithdrawOut", new_balance=0, fee=0, net_payout=5000000))),
    )
    prompt = (
        "### Task 2: `withdraw`\n"
        "- **Brick name:** `withdraw`\n"
        "- **Params:** `balance` (`Int`), `amount` (`Int`), `vip` (`Bool`)\n"
        "- **Returns:** `Result` of `WithdrawOut` / `EscrowErr`\n"
        "- **Record `WithdrawOut`:** fields `new_balance` (`Int`), `fee` (`Int`), `net_payout` (`Int`)\n"
        "- **Enum `EscrowErr`:** variants `InvalidAmount`, `InsufficientFunds`\n"
        "- **Preconditions:** `0 <= balance <= 10^12`, `-10^12 <= amount <= 10^12`.\n"
        "- **Rules (use the syntax in `GUIDE.md`):**\n"
        "  1. If `amount <= 0`, return error `InvalidAmount`.\n"
        "  2. Compute `fee` (exact integer floor division `div`):\n"
        "     - If `vip` is true OR `amount <= 10000`: `fee = 0`.\n"
        "     - Else if `amount <= 100000`: `raw = (amount * 2) div 100`; `fee = max(50, raw)`.\n"
        "     - Else (`amount > 100000`): `raw = amount div 100`; `fee = min(25000, raw)`.\n"
        "  3. `total = amount + fee`. If `total > balance`, return error `InsufficientFunds`.\n"
        "  4. Return ok `WithdrawOut` with `new_balance = balance - total`, `fee = fee`, `net_payout = amount`.\n"
        "- **Z3 Formal Postconditions (must hold for ALL inputs):** `new_balance >= 0`, `fee >= 0`, `net_payout == amount`, `new_balance + fee + net_payout == balance`, and `vip => fee == 0`.\n"
    )
    return TaskSpec("task2", "withdraw", (("balance", "Int"), ("amount", "Int"), ("vip", "Bool")), "Result<WithdrawOut, EscrowErr>", tenv, pre, post, cases, prompt)


def build_task3_cases() -> tuple[tuple[dict[str, object], object], ...]:
    return (
        ({"state": make_rec("Bucket", tokens=5, last_tick=10), "now": 9, "cost": 1, "capacity": 10, "refill_per_tick": 1}, make_err(make_enum("LimiterErr", "ClockRegression"))),
        ({"state": make_rec("Bucket", tokens=5, last_tick=10), "now": 10, "cost": 0, "capacity": 10, "refill_per_tick": 1}, make_err(make_enum("LimiterErr", "InvalidCost"))),
        ({"state": make_rec("Bucket", tokens=5, last_tick=10), "now": 10, "cost": -2, "capacity": 10, "refill_per_tick": 1}, make_err(make_enum("LimiterErr", "InvalidCost"))),
        ({"state": make_rec("Bucket", tokens=5, last_tick=10), "now": 10, "cost": 11, "capacity": 10, "refill_per_tick": 1}, make_err(make_enum("LimiterErr", "CostExceedsCapacity"))),
        ({"state": make_rec("Bucket", tokens=2, last_tick=10), "now": 13, "cost": 7, "capacity": 10, "refill_per_tick": 2}, make_ok(make_rec("StepOut", allowed=True, next=make_rec("Bucket", tokens=1, last_tick=13), wait_ticks=0))),
        ({"state": make_rec("Bucket", tokens=2, last_tick=10), "now": 11, "cost": 9, "capacity": 10, "refill_per_tick": 2}, make_ok(make_rec("StepOut", allowed=False, next=make_rec("Bucket", tokens=4, last_tick=11), wait_ticks=3))),
        ({"state": make_rec("Bucket", tokens=2, last_tick=10), "now": 11, "cost": 6, "capacity": 10, "refill_per_tick": 2}, make_ok(make_rec("StepOut", allowed=False, next=make_rec("Bucket", tokens=4, last_tick=11), wait_ticks=1))),
        ({"state": make_rec("Bucket", tokens=2, last_tick=10), "now": 20, "cost": 5, "capacity": 10, "refill_per_tick": 0}, make_ok(make_rec("StepOut", allowed=False, next=make_rec("Bucket", tokens=2, last_tick=20), wait_ticks=-1))),
        ({"state": make_rec("Bucket", tokens=5, last_tick=10), "now": 20, "cost": 5, "capacity": 10, "refill_per_tick": 0}, make_ok(make_rec("StepOut", allowed=True, next=make_rec("Bucket", tokens=0, last_tick=20), wait_ticks=0))),
        ({"state": make_rec("Bucket", tokens=0, last_tick=0), "now": 3000000000000000000, "cost": 10, "capacity": 1000000000, "refill_per_tick": 1000000000}, make_ok(make_rec("StepOut", allowed=True, next=make_rec("Bucket", tokens=999999990, last_tick=3000000000000000000), wait_ticks=0))),
    )


def build_task3() -> TaskSpec:
    tenv = TypeEnv(
        records={
            "Bucket": RecordDef("Bucket", (("tokens", "Int"), ("last_tick", "Int"))),
            "StepOut": RecordDef("StepOut", (("allowed", "Bool"), ("next", "Bucket"), ("wait_ticks", "Int"))),
        },
        enums={
            "LimiterErr": EnumDef("LimiterErr", ("ClockRegression", "InvalidCost", "CostExceedsCapacity")),
        },
    )
    pre = (
        "(> capacity 0)",
        "(<= capacity 1000000000)",
        "(>= refill_per_tick 0)",
        "(<= refill_per_tick 1000000000)",
        "(>= (Bucket_tokens state) 0)",
        "(<= (Bucket_tokens state) capacity)",
        "(>= (Bucket_last_tick state) 0)",
        "(<= (Bucket_last_tick state) 4000000000000000000)",
        "(>= now 0)",
        "(<= now 4000000000000000000)",
        "(>= cost (- 1000000000))",
        "(<= cost 2000000000)",
    )
    post = (
        ("tokens_in_bounds", "(=> res_is_ok (and (>= (Bucket_tokens (StepOut_next res_ok)) 0) (<= (Bucket_tokens (StepOut_next res_ok)) capacity)))"),
        ("tick_updated", "(=> res_is_ok (= (Bucket_last_tick (StepOut_next res_ok)) now))"),
        ("allowed_wait_zero", "(=> (and res_is_ok (StepOut_allowed res_ok)) (= (StepOut_wait_ticks res_ok) 0))"),
        ("denied_zero_refill", "(=> (and res_is_ok (not (StepOut_allowed res_ok)) (= refill_per_tick 0)) (= (StepOut_wait_ticks res_ok) (- 1)))"),
        ("denied_pos_wait", "(=> (and res_is_ok (not (StepOut_allowed res_ok)) (> refill_per_tick 0)) (> (StepOut_wait_ticks res_ok) 0))"),
    )
    prompt = (
        "### Task 3: `step_bucket`\n"
        "- **Brick name:** `step_bucket`\n"
        "- **Params:** `state` (`Bucket`), `now` (`Int`), `cost` (`Int`), `capacity` (`Int`), `refill_per_tick` (`Int`)\n"
        "- **Returns:** `Result` of `StepOut` / `LimiterErr`\n"
        "- **Record `Bucket`:** fields `tokens` (`Int`), `last_tick` (`Int`)\n"
        "- **Record `StepOut`:** fields `allowed` (`Bool`), `next` (`Bucket`), `wait_ticks` (`Int`)\n"
        "- **Enum `LimiterErr`:** variants `ClockRegression`, `InvalidCost`, `CostExceedsCapacity`\n"
        "- **Preconditions:** `1 <= capacity <= 10^9`, `0 <= refill_per_tick <= 10^9`, `0 <= state.tokens <= capacity`, `0 <= state.last_tick <= 4*10^18`, `0 <= now <= 4*10^18`, `-10^9 <= cost <= 2*10^9`.\n"
        "- **Rules (check in this exact order; use the syntax in `GUIDE.md`):**\n"
        "  1. If `now < state.last_tick`, return error `ClockRegression`.\n"
        "  2. If `cost <= 0`, return error `InvalidCost`.\n"
        "  3. If `cost > capacity`, return error `CostExceedsCapacity`.\n"
        "  4. Compute `dt = now - state.last_tick` and `refilled = min(capacity, state.tokens + dt * refill_per_tick)` **WITHOUT Int64 overflow** (note: `dt` can be up to `4*10^18`, so guard `refill_per_tick == 0` and `dt >= capacity` before multiplying!).\n"
        "  5. If `refilled >= cost`: return ok `StepOut` with `allowed = true`, `next = Bucket(tokens: refilled - cost, last_tick: now)`, `wait_ticks = 0`.\n"
        "  6. Else (`refilled < cost`): let `shortfall = cost - refilled`; if `refill_per_tick == 0`, `wait_ticks = -1`, else ceiling division `wait_ticks = (shortfall + refill_per_tick - 1) div refill_per_tick`. Return ok `StepOut` with `allowed = false`, `next = Bucket(tokens: refilled, last_tick: now)`, `wait_ticks = wait_ticks`.\n"
        "- **Z3 Formal Postconditions (must hold for ALL inputs):** Int64 overflow-free, `0 <= next.tokens <= capacity`, `next.last_tick == now`, `allowed => wait_ticks == 0`, and `!allowed => (refill_per_tick == 0 => wait_ticks == -1) && (refill_per_tick > 0 => wait_ticks > 0)`.\n"
    )
    return TaskSpec(
        "task3",
        "step_bucket",
        (("state", "Bucket"), ("now", "Int"), ("cost", "Int"), ("capacity", "Int"), ("refill_per_tick", "Int")),
        "Result<StepOut, LimiterErr>",
        tenv,
        pre,
        post,
        build_task3_cases(),
        prompt,
    )


def get_all_tasks() -> dict[str, TaskSpec]:
    t1 = build_task1()
    t2 = build_task2()
    t3 = build_task3()
    return {t1.task_id: t1, t2.task_id: t2, t3.task_id: t3}
