use mirage_cli::commands::{
    cmd_spec_probe, cmd_spec_probe_signature, cmd_spec_probe_with_signature, cmd_world_admit_scar,
    cmd_world_clone, cmd_world_commit, cmd_world_fuzz, cmd_world_init, cmd_world_rewind,
    cmd_world_status, cmd_world_swap,
};
use mirage_cli::mcp::handle_mcp_request;
use mirage_cli::phase2::{
    cmd_world_diff_histories, cmd_world_diff_histories_with_alts, cmd_world_impact,
    cmd_world_obligate_add, cmd_world_obligate_add_with_auth, cmd_world_obligate_approve,
    cmd_world_obligate_list, cmd_world_obligate_lock_owner, cmd_world_obligate_migrate,
    cmd_world_obligate_review, cmd_world_obligate_status, cmd_world_obligate_status_with_auth,
    cmd_world_obligate_verify, cmd_world_schema,
};
use mirage_core::json::{JsonVal, parse_json};
use mirage_world::organism::{CallRequest, OrganismRuntime, StateInput};
use std::fs;
use std::io::{Read, Write};
use std::net::TcpListener;
use std::path::PathBuf;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::thread;
use std::time::{SystemTime, UNIX_EPOCH};

static TEST_COUNTER: AtomicU64 = AtomicU64::new(0);

fn temp_world_dir(tag: &str) -> PathBuf {
    let n = TEST_COUNTER.fetch_add(1, Ordering::Relaxed);
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_nanos();
    let dir = std::env::temp_dir().join(format!(
        "mirage_phase2_{tag}_{}_{}_{}",
        std::process::id(),
        nanos,
        n
    ));
    fs::create_dir_all(&dir).unwrap();
    dir
}

const ROOM_SCHEMA: &str = r#"
enum Guest { Alice, Bob, Cy }
enum Action { Book, Move, Cancel }
record Ticket { hour: Int[0..=2], issued: Int[0..=2] }
record Calendar { alice: Ticket, bob: Ticket, cy: Ticket }
record Request { who: Guest, action: Action, hour: Int[1..=2], day: Int[1..=2] }
record Reply { accepted: Bool, state: Calendar }
"#;

fn room_source(
    reissue_on_move: bool,
    keep_cancel_issued: bool,
    pause_new_second_seat: bool,
    blanket_ban: bool,
    waiting_period: bool,
) -> String {
    let move_issued = if reissue_on_move {
        "r.day"
    } else {
        "mine.issued"
    };
    let cancel_issued = if waiting_period {
        "r.day"
    } else if keep_cancel_issued {
        "mine.issued"
    } else {
        "0"
    };
    let share_ok = if pause_new_second_seat {
        "false"
    } else {
        "others_count < 2 && other_old == false && issued == 2"
    };
    let allow_expr = if blanket_ban {
        "false"
    } else if waiting_period {
        "(mine.hour != 0 || mine.issued == 0) && (others_count == 0 || share_allowed)"
    } else {
        "others_count == 0 || share_allowed"
    };
    format!(
        r#"
brick request(c: Calendar, r: Request) -> Result<Reply, Str> {{
    let mine = match r.who {{
        Guest::Alice => c.alice,
        Guest::Bob => c.bob,
        Guest::Cy => c.cy,
    }};
    let left = match r.who {{
        Guest::Alice => c.bob,
        Guest::Bob => c.alice,
        Guest::Cy => c.alice,
    }};
    let right = match r.who {{
        Guest::Alice => c.cy,
        Guest::Bob => c.cy,
        Guest::Cy => c.bob,
    }};
    match r.action {{
        Action::Cancel => {{
            if (mine.hour != r.hour) {{
                Ok(Reply {{ accepted: false, state: c }})
            }} else {{
                let cleared = Ticket {{ hour: 0, issued: {cancel_issued} }};
                let next_c = match r.who {{
                    Guest::Alice => Calendar {{ alice: cleared, ..c }},
                    Guest::Bob => Calendar {{ bob: cleared, ..c }},
                    Guest::Cy => Calendar {{ cy: cleared, ..c }},
                }};
                Ok(Reply {{ accepted: true, state: next_c }})
            }}
        }},
        Action::Move => {{
            if (mine.hour == 0 || mine.hour == r.hour) {{
                Ok(Reply {{ accepted: false, state: c }})
            }} else {{
                let issued = {move_issued};
                let others_count = (if (left.hour == r.hour) {{ 1 }} else {{ 0 }})
                    + (if (right.hour == r.hour) {{ 1 }} else {{ 0 }});
                let other_old = (left.hour == r.hour && left.issued == 1)
                    || (right.hour == r.hour && right.issued == 1);
                let share_allowed = {share_ok};
                let ok_move = {allow_expr};
                if (!ok_move) {{
                    Ok(Reply {{ accepted: false, state: c }})
                }} else {{
                    let moved = Ticket {{ hour: r.hour, issued: issued }};
                    let next_c = match r.who {{
                        Guest::Alice => Calendar {{ alice: moved, ..c }},
                        Guest::Bob => Calendar {{ bob: moved, ..c }},
                        Guest::Cy => Calendar {{ cy: moved, ..c }},
                    }};
                    Ok(Reply {{ accepted: true, state: next_c }})
                }}
            }}
        }},
        Action::Book => {{
            if (mine.hour != 0) {{
                Ok(Reply {{ accepted: false, state: c }})
            }} else {{
                let issued = if (mine.issued != 0) {{ mine.issued }} else {{ r.day }};
                let others_count = (if (left.hour == r.hour) {{ 1 }} else {{ 0 }})
                    + (if (right.hour == r.hour) {{ 1 }} else {{ 0 }});
                let other_old = (left.hour == r.hour && left.issued == 1)
                    || (right.hour == r.hour && right.issued == 1);
                let share_allowed = {share_ok};
                let ok_book = {allow_expr};
                if (!ok_book) {{
                    Ok(Reply {{ accepted: false, state: c }})
                }} else {{
                    let booked = Ticket {{ hour: r.hour, issued: issued }};
                    let next_c = match r.who {{
                        Guest::Alice => Calendar {{ alice: booked, ..c }},
                        Guest::Bob => Calendar {{ bob: booked, ..c }},
                        Guest::Cy => Calendar {{ cy: booked, ..c }},
                    }};
                    Ok(Reply {{ accepted: true, state: next_c }})
                }}
            }}
        }},
    }}
}}
"#
    )
}

fn cal_json(a: (i64, i64), b: (i64, i64), c: (i64, i64)) -> JsonVal {
    let t = |p: (i64, i64)| {
        JsonVal::obj(vec![
            ("hour", JsonVal::Int(p.0)),
            ("issued", JsonVal::Int(p.1)),
        ])
    };
    JsonVal::obj(vec![("alice", t(a)), ("bob", t(b)), ("cy", t(c))])
}

fn req_json(who: &str, action: &str, hour: i64, day: i64) -> JsonVal {
    JsonVal::obj(vec![
        ("who", JsonVal::Str(who.to_string())),
        ("action", JsonVal::Str(action.to_string())),
        ("hour", JsonVal::Int(hour)),
        ("day", JsonVal::Int(day)),
    ])
}

#[test]
fn stateful_scar_replay_catches_intermediate_state_regression() {
    let dir = temp_world_dir("stateful_scar");
    let reissue_src = room_source(true, false, false, false, false);
    let carry_src = room_source(false, false, false, false, false);
    cmd_world_init(
        &dir,
        ROOM_SCHEMA,
        &[("Room.request".to_string(), reissue_src.clone())],
    )
    .unwrap();

    let start_cal = cal_json((1, 1), (0, 0), (0, 0));
    let recorded_after_reissue = cal_json((2, 2), (0, 0), (0, 0));
    let move_req = req_json("Alice", "Move", 2, 2);
    let book_req = req_json("Bob", "Book", 2, 2);

    let legacy_stateless_scar = JsonVal::obj(vec![
        ("scar_id", JsonVal::Str("scar_stateless_move".to_string())),
        (
            "attack_class",
            JsonVal::Str("MOVE_REISSUE_REGRESSION".to_string()),
        ),
        (
            "events",
            JsonVal::Arr(vec![
                JsonVal::obj(vec![
                    ("box", JsonVal::Str("Room.request".to_string())),
                    (
                        "args",
                        JsonVal::Arr(vec![start_cal.clone(), move_req.clone()]),
                    ),
                ]),
                JsonVal::obj(vec![
                    ("box", JsonVal::Str("Room.request".to_string())),
                    (
                        "args",
                        JsonVal::Arr(vec![recorded_after_reissue.clone(), book_req.clone()]),
                    ),
                ]),
            ]),
        ),
        (
            "forbidden_assertion",
            JsonVal::obj(vec![
                ("step", JsonVal::Int(1)),
                (
                    "json_path_eq",
                    JsonVal::obj(vec![
                        ("path", JsonVal::Str("ok.accepted".to_string())),
                        ("value", JsonVal::Bool(false)),
                    ]),
                ),
            ]),
        ),
    ]);
    cmd_world_admit_scar(&dir, &legacy_stateless_scar.to_compact_string()).unwrap();
    cmd_world_swap(&dir, "Room.request", &carry_src, false).unwrap();
    let blind_fuzz = cmd_world_fuzz(&dir, Some(4), None).unwrap();
    assert_eq!(blind_fuzz.get("ok").and_then(JsonVal::as_bool), Some(true));

    let stateful_scar = JsonVal::obj(vec![
        ("scar_id", JsonVal::Str("scar_stateful_move".to_string())),
        (
            "attack_class",
            JsonVal::Str("MOVE_REISSUE_REGRESSION".to_string()),
        ),
        (
            "initial_state",
            JsonVal::obj(vec![("room", start_cal.clone())]),
        ),
        (
            "events",
            JsonVal::Arr(vec![
                JsonVal::obj(vec![
                    ("box", JsonVal::Str("Room.request".to_string())),
                    ("state_key", JsonVal::Str("room".to_string())),
                    ("state_arg_index", JsonVal::Int(0)),
                    ("args", JsonVal::Arr(vec![start_cal, move_req])),
                ]),
                JsonVal::obj(vec![
                    ("box", JsonVal::Str("Room.request".to_string())),
                    ("state_key", JsonVal::Str("room".to_string())),
                    ("state_arg_index", JsonVal::Int(0)),
                    ("args", JsonVal::Arr(vec![recorded_after_reissue, book_req])),
                ]),
            ]),
        ),
        (
            "forbidden_assertion",
            JsonVal::obj(vec![
                ("step", JsonVal::Int(1)),
                (
                    "json_path_eq",
                    JsonVal::obj(vec![
                        ("path", JsonVal::Str("ok.accepted".to_string())),
                        ("value", JsonVal::Bool(false)),
                    ]),
                ),
            ]),
        ),
    ]);
    cmd_world_admit_scar(&dir, &stateful_scar.to_compact_string()).unwrap();
    let caught = cmd_world_fuzz(&dir, Some(4), None).unwrap();
    assert_eq!(caught.get("ok").and_then(JsonVal::as_bool), Some(false));
    assert_eq!(
        caught.get("blocked_by").and_then(JsonVal::as_str),
        Some("SCAR:scar_stateful_move")
    );
    assert!(cmd_world_commit(&dir).is_err());

    cmd_world_swap(&dir, "Room.request", &reissue_src, false).unwrap();
    let fixed = cmd_world_fuzz(&dir, Some(4), None).unwrap();
    assert_eq!(fixed.get("ok").and_then(JsonVal::as_bool), Some(true));
    assert!(cmd_world_commit(&dir).is_ok());

    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn scoped_obligations_prevent_autoimmunity_and_blanket_ban() {
    let dir = temp_world_dir("scoped_obligations");
    let healthy = room_source(false, false, false, false, false);
    let paused = room_source(false, false, true, false, false);
    let stale_cancel = room_source(false, true, false, false, false);
    let blanket_ban = room_source(false, false, false, true, false);
    let waiting = room_source(false, false, false, false, true);

    cmd_world_init(
        &dir,
        ROOM_SCHEMA,
        &[("Room.request".to_string(), healthy.clone())],
    )
    .unwrap();

    let booked_start = cal_json((1, 1), (2, 2), (0, 0));
    let absent_start = cal_json((0, 0), (2, 2), (0, 0));
    let empty_start = cal_json((0, 0), (0, 0), (0, 0));
    let step = |r: JsonVal| {
        JsonVal::obj(vec![
            ("box", JsonVal::Str("Room.request".to_string())),
            ("state_key", JsonVal::Str("room".to_string())),
            ("state_arg_index", JsonVal::Int(0)),
            ("args", JsonVal::Arr(vec![r])),
        ])
    };
    let visible = JsonVal::Arr(vec![
        JsonVal::Str("ok.accepted".to_string()),
        JsonVal::Str("ok.state.alice.hour".to_string()),
        JsonVal::Str("ok.state.bob.hour".to_string()),
        JsonVal::Str("ok.state.cy.hour".to_string()),
    ]);

    let paired_ob = JsonVal::obj(vec![
        ("id", JsonVal::Str("ob_cancel_equiv".to_string())),
        (
            "title",
            JsonVal::Str("Canceled day-1 ticket has same future options as never held".to_string()),
        ),
        ("status", JsonVal::Str("authorized".to_string())),
        (
            "rationale",
            JsonVal::Str("Owner approved cancellation reset invariant".to_string()),
        ),
        (
            "scope",
            JsonVal::obj(vec![(
                "slots",
                JsonVal::Arr(vec![JsonVal::Str("Room.request".to_string())]),
            )]),
        ),
        ("kind", JsonVal::Str("paired_equivalence".to_string())),
        (
            "primary",
            JsonVal::obj(vec![
                ("initial_state", JsonVal::obj(vec![("room", booked_start)])),
                (
                    "steps",
                    JsonVal::Arr(vec![
                        step(req_json("Alice", "Cancel", 1, 2)),
                        step(req_json("Alice", "Book", 2, 2)),
                    ]),
                ),
            ]),
        ),
        (
            "control",
            JsonVal::obj(vec![
                ("initial_state", JsonVal::obj(vec![("room", absent_start)])),
                (
                    "steps",
                    JsonVal::Arr(vec![step(req_json("Alice", "Book", 2, 2))]),
                ),
            ]),
        ),
        ("visible_paths", visible),
        ("primary_skip_prefix", JsonVal::Int(1)),
    ]);

    let cap_ob = JsonVal::obj(vec![
        ("id", JsonVal::Str("ob_open_book".to_string())),
        (
            "title",
            JsonVal::Str("Open slot booking remains allowed".to_string()),
        ),
        ("status", JsonVal::Str("authorized".to_string())),
        (
            "rationale",
            JsonVal::Str("Prevent blanket refusal from passing paired equivalence".to_string()),
        ),
        ("kind", JsonVal::Str("capability".to_string())),
        (
            "trajectory",
            JsonVal::obj(vec![
                (
                    "initial_state",
                    JsonVal::obj(vec![("room", empty_start.clone())]),
                ),
                (
                    "steps",
                    JsonVal::Arr(vec![step(req_json("Alice", "Book", 1, 2))]),
                ),
            ]),
        ),
        (
            "expected_assertion",
            JsonVal::obj(vec![
                ("step", JsonVal::Int(0)),
                (
                    "json_path_eq",
                    JsonVal::obj(vec![
                        ("path", JsonVal::Str("ok.accepted".to_string())),
                        ("value", JsonVal::Bool(true)),
                    ]),
                ),
            ]),
        ),
    ]);

    let provisional_ob = JsonVal::obj(vec![
        ("id", JsonVal::Str("ob_advisory_only".to_string())),
        (
            "title",
            JsonVal::Str("Unconfirmed advisory note".to_string()),
        ),
        ("status", JsonVal::Str("provisional".to_string())),
        ("kind", JsonVal::Str("capability".to_string())),
        (
            "trajectory",
            JsonVal::obj(vec![
                ("initial_state", JsonVal::obj(vec![("room", empty_start)])),
                (
                    "steps",
                    JsonVal::Arr(vec![step(req_json("Alice", "Cancel", 1, 2))]),
                ),
            ]),
        ),
        (
            "expected_assertion",
            JsonVal::obj(vec![
                ("step", JsonVal::Int(0)),
                (
                    "json_path_eq",
                    JsonVal::obj(vec![
                        ("path", JsonVal::Str("ok.accepted".to_string())),
                        ("value", JsonVal::Bool(true)),
                    ]),
                ),
            ]),
        ),
    ]);

    cmd_world_obligate_add(&dir, &paired_ob.to_compact_string()).unwrap();
    cmd_world_obligate_add(&dir, &cap_ob.to_compact_string()).unwrap();
    cmd_world_obligate_add(&dir, &provisional_ob.to_compact_string()).unwrap();

    let status_before = cmd_world_status(&dir).unwrap();
    assert_eq!(
        status_before
            .get("authorized_obligations_count")
            .and_then(JsonVal::as_i64),
        Some(2)
    );

    cmd_world_swap(&dir, "Room.request", &paused, false).unwrap();
    let pause_fuzz = cmd_world_fuzz(&dir, Some(4), None).unwrap();
    assert_eq!(pause_fuzz.get("ok").and_then(JsonVal::as_bool), Some(true));
    assert_eq!(
        pause_fuzz
            .get("obligations")
            .and_then(|o| o.get("advisory_failed"))
            .and_then(JsonVal::as_i64),
        Some(1)
    );
    assert!(cmd_world_commit(&dir).is_ok());

    cmd_world_swap(&dir, "Room.request", &stale_cancel, false).unwrap();
    let rec_fuzz = cmd_world_fuzz(&dir, Some(4), None).unwrap();
    assert_eq!(rec_fuzz.get("ok").and_then(JsonVal::as_bool), Some(false));
    assert_eq!(
        rec_fuzz.get("blocked_by").and_then(JsonVal::as_str),
        Some("OBLIGATION:ob_cancel_equiv")
    );
    assert!(cmd_world_commit(&dir).is_err());

    cmd_world_swap(&dir, "Room.request", &blanket_ban, false).unwrap();
    let ban_fuzz = cmd_world_fuzz(&dir, Some(4), None).unwrap();
    assert_eq!(ban_fuzz.get("ok").and_then(JsonVal::as_bool), Some(false));
    assert_eq!(
        ban_fuzz.get("blocked_by").and_then(JsonVal::as_str),
        Some("OBLIGATION:ob_open_book")
    );
    assert!(cmd_world_commit(&dir).is_err());

    cmd_world_swap(&dir, "Room.request", &waiting, false).unwrap();
    let wait_blocked = cmd_world_fuzz(&dir, Some(4), None).unwrap();
    assert_eq!(
        wait_blocked.get("ok").and_then(JsonVal::as_bool),
        Some(false)
    );
    assert!(cmd_world_obligate_status(&dir, "ob_cancel_equiv", "superseded", "", None).is_err());
    cmd_world_obligate_status(
        &dir,
        "ob_cancel_equiv",
        "superseded",
        "Owner introduced same-day waiting period after cancel",
        Some("ob_waiting_period_v2"),
    )
    .unwrap();
    assert!(cmd_world_commit(&dir).is_err());
    let wait_ok = cmd_world_fuzz(&dir, Some(4), None).unwrap();
    assert_eq!(wait_ok.get("ok").and_then(JsonVal::as_bool), Some(true));
    assert!(cmd_world_commit(&dir).is_ok());

    let listed = cmd_world_obligate_list(&dir, Some("superseded"), None).unwrap();
    assert_eq!(listed.get("count").and_then(JsonVal::as_i64), Some(1));

    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn distinguishing_history_bfs_and_stateful_wal_escalation() {
    let dir = temp_world_dir("history_diff");
    let healthy = room_source(false, false, false, false, false);
    let stale_cancel = room_source(false, true, false, false, false);
    cmd_world_init(
        &dir,
        ROOM_SCHEMA,
        &[("Room.request".to_string(), healthy.clone())],
    )
    .unwrap();

    let refactor = healthy.replace("left.hour == r.hour", "r.hour == left.hour");
    cmd_world_swap(&dir, "Room.request", &refactor, false).unwrap();

    let step = |r: JsonVal| {
        JsonVal::obj(vec![
            ("box", JsonVal::Str("Room.request".to_string())),
            ("state_key", JsonVal::Str("room".to_string())),
            ("state_arg_index", JsonVal::Int(0)),
            ("args", JsonVal::Arr(vec![r])),
        ])
    };
    let spec = JsonVal::obj(vec![
        (
            "roots",
            JsonVal::Arr(vec![JsonVal::obj(vec![(
                "room",
                cal_json((1, 1), (2, 2), (0, 0)),
            )])]),
        ),
        (
            "actions",
            JsonVal::Arr(vec![
                step(req_json("Alice", "Cancel", 1, 2)),
                step(req_json("Alice", "Book", 2, 2)),
            ]),
        ),
        (
            "visible_paths",
            JsonVal::Arr(vec![
                JsonVal::Str("ok.accepted".to_string()),
                JsonVal::Str("ok.state.alice.hour".to_string()),
                JsonVal::Str("ok.state.bob.hour".to_string()),
                JsonVal::Str("ok.state.cy.hour".to_string()),
            ]),
        ),
        ("max_depth", JsonVal::Int(4)),
        ("max_states", JsonVal::Int(256)),
        ("max_witnesses", JsonVal::Int(3)),
    ]);

    let equiv = cmd_world_diff_histories(&dir, Some(&spec.to_compact_string()), None, &[]).unwrap();
    assert_eq!(
        equiv.get("equivalent").and_then(JsonVal::as_bool),
        Some(true)
    );
    assert_eq!(
        equiv.get("truncated").and_then(JsonVal::as_bool),
        Some(false)
    );

    let mut rt = OrganismRuntime::open(&dir, 1000, None).unwrap();
    let mut init_map = std::collections::BTreeMap::new();
    init_map.insert("room".to_string(), cal_json((1, 1), (2, 2), (0, 0)));
    rt.reset_biz_state(init_map).unwrap();
    for r in [
        req_json("Alice", "Cancel", 1, 2),
        req_json("Alice", "Book", 2, 2),
    ] {
        let req = CallRequest {
            slot_id: "Room.request".to_string(),
            args: vec![r],
            cred_id: None,
            budget_cost: 0,
            state_key: Some("room".to_string()),
            read_keys: Vec::new(),
            write_keys: Vec::new(),
            state_arg_index: Some(0),
            record_wal: true,
        };
        let inputs = Vec::<StateInput>::new();
        rt.call_slot_with_inputs(&req, &inputs).unwrap();
    }
    drop(rt);

    cmd_world_swap(&dir, "Room.request", &stale_cancel, false).unwrap();
    let bfs = cmd_world_diff_histories(&dir, Some(&spec.to_compact_string()), None, &[]).unwrap();
    assert_eq!(
        bfs.get("equivalent").and_then(JsonVal::as_bool),
        Some(false)
    );
    let witnesses = bfs.get("witnesses").and_then(JsonVal::as_arr).unwrap();
    assert!(!witnesses.is_empty());
    let first = &witnesses[0];
    assert_eq!(
        first
            .get("steps")
            .and_then(JsonVal::as_arr)
            .map(<[JsonVal]>::len),
        Some(2)
    );
    assert_eq!(
        first.get("classification").and_then(JsonVal::as_str),
        Some("lost_capability")
    );

    let suggested = first.get("suggested_obligation").unwrap();
    let ob_id = suggested.get("id").and_then(JsonVal::as_str).unwrap();
    cmd_world_obligate_add(&dir, &suggested.to_compact_string()).unwrap();
    cmd_world_obligate_status(
        &dir,
        ob_id,
        "authorized",
        "Owner preserves post-cancel booking",
        None,
    )
    .unwrap();
    let verify_bug = cmd_world_obligate_verify(&dir, None, None).unwrap();
    assert_eq!(verify_bug.get("ok").and_then(JsonVal::as_bool), Some(false));

    let wal_vis = vec![
        "ok.accepted".to_string(),
        "ok.state.alice.hour".to_string(),
        "ok.state.bob.hour".to_string(),
        "ok.state.cy.hour".to_string(),
    ];
    let wal_diff = cmd_world_diff_histories(&dir, None, None, &wal_vis).unwrap();
    assert_eq!(
        wal_diff.get("mode").and_then(JsonVal::as_str),
        Some("stateful_wal")
    );
    assert_eq!(
        wal_diff.get("equivalent").and_then(JsonVal::as_bool),
        Some(false)
    );
    assert_eq!(
        wal_diff
            .get("witnesses")
            .and_then(JsonVal::as_arr)
            .and_then(|w| w.first())
            .and_then(|w| w.get("steps"))
            .and_then(JsonVal::as_arr)
            .map(<[JsonVal]>::len),
        Some(2)
    );

    let _ = fs::remove_dir_all(&dir);
}

const CAFE_SCHEMA: &str = r#"
enum Phase { New, Waiting, Ready, Collected }
enum Action { Place, Prepare, Collect }
record Decision { accepted: Bool, phase: Phase, pickup_key: Int }
"#;

const CAFE_PAUSED_BRICK: &str = r#"
brick prepare(current: Phase, action: Action, sequence: Int) -> Decision
    requires sequence > 0
    ensures result.accepted == ((current == Phase::New && action == Action::Place) || (current == Phase::Waiting && action == Action::Prepare) || (current == Phase::Ready && action == Action::Collect))
    ensures result.accepted || result.phase == current
    ensures !result.accepted || action != Action::Place || result.phase == Phase::Waiting
    ensures !result.accepted || action != Action::Prepare || result.phase == Phase::Ready
    ensures !result.accepted || action != Action::Collect || result.phase == Phase::Collected
    ensures result.pickup_key == 0
{
    let place = current == Phase::New && action == Action::Place;
    let ready = current == Phase::Waiting && action == Action::Prepare;
    let collect = current == Phase::Ready && action == Action::Collect;
    let next = if (place) { Phase::Waiting } else {
        if (ready) { Phase::Ready } else { if (collect) { Phase::Collected } else { current } }
    };
    Decision {
        accepted: place || ready || collect,
        phase: next,
        pickup_key: 0
    }
}
"#;

fn spawn_board_server(
    customer_fixed: Arc<AtomicBool>,
    stop: Arc<AtomicBool>,
) -> (u16, thread::JoinHandle<()>) {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    listener.set_nonblocking(true).unwrap();
    let port = listener.local_addr().unwrap().port();
    let handle = thread::spawn(move || {
        while !stop.load(Ordering::Relaxed) {
            if let Ok((mut stream, _)) = listener.accept() {
                let mut buf = [0u8; 1024];
                let n = stream.read(&mut buf).unwrap_or(0);
                let req = String::from_utf8_lossy(&buf[..n]);
                let body = if req.contains("GET /staff ") {
                    "<html>#102 #103</html>"
                } else if customer_fixed.load(Ordering::Relaxed) {
                    "<html>#102</html>"
                } else {
                    "<html>#102 #103</html>"
                };
                let resp = format!(
                    "HTTP/1.1 200 OK\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                    body.len()
                );
                let _ = stream.write_all(resp.as_bytes());
            } else {
                thread::sleep(std::time::Duration::from_millis(10));
            }
        }
    });
    (port, handle)
}

#[test]
fn cross_stack_consumer_impact_detects_downstream_violation_and_staleness() {
    let dir = temp_world_dir("impact");
    cmd_world_init(
        &dir,
        CAFE_SCHEMA,
        &[("Coffee.prepare".to_string(), CAFE_PAUSED_BRICK.to_string())],
    )
    .unwrap();
    let staff_file = dir.join("staff.html");
    let customer_file = dir.join("customer.html");
    fs::write(&staff_file, "<div>staff v1</div>").unwrap();
    fs::write(&customer_file, "<div>customer v1</div>").unwrap();

    let customer_fixed = Arc::new(AtomicBool::new(false));
    let stop = Arc::new(AtomicBool::new(false));
    let (port, handle) = spawn_board_server(Arc::clone(&customer_fixed), Arc::clone(&stop));

    let manifest = JsonVal::obj(vec![
        ("capability", JsonVal::Str("pickup.ready".to_string())),
        ("slot", JsonVal::Str("Coffee.prepare".to_string())),
        (
            "proposal",
            JsonVal::Str(
                "Hold ready drink on staff board without announcing to customers".to_string(),
            ),
        ),
        (
            "watched_files",
            JsonVal::Arr(vec![
                JsonVal::obj(vec![("path", JsonVal::Str("staff.html".to_string()))]),
                JsonVal::obj(vec![("path", JsonVal::Str("customer.html".to_string()))]),
            ]),
        ),
        (
            "consumers",
            JsonVal::Arr(vec![
                JsonVal::obj(vec![
                    ("id", JsonVal::Str("staff_board".to_string())),
                    ("file", JsonVal::Str("staff.html".to_string())),
                    ("audience", JsonVal::Str("staff".to_string())),
                    (
                        "probe",
                        JsonVal::obj(vec![
                            ("kind", JsonVal::Str("http".to_string())),
                            ("method", JsonVal::Str("GET".to_string())),
                            (
                                "url",
                                JsonVal::Str(format!("http://127.0.0.1:{port}/staff")),
                            ),
                        ]),
                    ),
                    (
                        "expect",
                        JsonVal::obj(vec![
                            ("http_status_eq", JsonVal::Int(200)),
                            ("output_contains", JsonVal::Str("#103".to_string())),
                        ]),
                    ),
                ]),
                JsonVal::obj(vec![
                    ("id", JsonVal::Str("customer_board".to_string())),
                    ("file", JsonVal::Str("customer.html".to_string())),
                    ("audience", JsonVal::Str("customer".to_string())),
                    (
                        "probe",
                        JsonVal::obj(vec![
                            ("kind", JsonVal::Str("http".to_string())),
                            ("method", JsonVal::Str("GET".to_string())),
                            (
                                "url",
                                JsonVal::Str(format!("http://127.0.0.1:{port}/customer")),
                            ),
                        ]),
                    ),
                    (
                        "expect",
                        JsonVal::obj(vec![
                            ("http_status_eq", JsonVal::Int(200)),
                            ("output_not_contains", JsonVal::Str("#103".to_string())),
                        ]),
                    ),
                ]),
                JsonVal::obj(vec![
                    ("id", JsonVal::Str("cmd_probe".to_string())),
                    ("file", JsonVal::Str("probe.sh".to_string())),
                    ("audience", JsonVal::Str("staff".to_string())),
                    (
                        "probe",
                        JsonVal::obj(vec![
                            ("kind", JsonVal::Str("command".to_string())),
                            (
                                "argv",
                                JsonVal::Arr(vec![
                                    JsonVal::Str("sh".to_string()),
                                    JsonVal::Str("-c".to_string()),
                                    JsonVal::Str("printf '{\"announced\":false}'".to_string()),
                                ]),
                            ),
                        ]),
                    ),
                    (
                        "expect",
                        JsonVal::obj(vec![(
                            "json_path_eq",
                            JsonVal::obj(vec![
                                ("path", JsonVal::Str("announced".to_string())),
                                ("value", JsonVal::Bool(false)),
                            ]),
                        )]),
                    ),
                ]),
            ]),
        ),
    ]);
    let manifest_path = dir.join(".mirage").join("impact.json");
    fs::write(&manifest_path, manifest.to_pretty_string()).unwrap();

    let first = cmd_world_impact(&dir, None, true, true).unwrap();
    assert_eq!(first.get("z3_ok").and_then(JsonVal::as_bool), Some(true));
    assert_eq!(
        first
            .get("obligations")
            .and_then(|o| o.get("ok"))
            .and_then(JsonVal::as_bool),
        Some(true)
    );
    assert_eq!(
        first.get("ship_ready").and_then(JsonVal::as_bool),
        Some(false)
    );
    assert_eq!(
        first.get("summary").and_then(JsonVal::as_str),
        Some("Z3 green, obligations green, 1 downstream consumer violates proposal")
    );

    customer_fixed.store(true, Ordering::Relaxed);
    fs::write(&staff_file, "<div>staff v2 edited</div>").unwrap();
    let stale = cmd_world_impact(&dir, None, false, true).unwrap();
    assert_eq!(
        stale.get("ship_ready").and_then(JsonVal::as_bool),
        Some(false)
    );
    assert_eq!(
        stale
            .get("stale_files")
            .and_then(JsonVal::as_arr)
            .map(<[JsonVal]>::len),
        Some(1)
    );

    let green = cmd_world_impact(&dir, None, true, true).unwrap();
    assert_eq!(
        green.get("ship_ready").and_then(JsonVal::as_bool),
        Some(true)
    );
    assert_eq!(
        green.get("summary").and_then(JsonVal::as_str),
        Some("Z3 green, obligations green, 3/3 consumers pass")
    );

    stop.store(true, Ordering::Relaxed);
    let _ = handle.join();

    let down = cmd_world_impact(&dir, None, false, false).unwrap();
    assert_eq!(
        down.get("ship_ready").and_then(JsonVal::as_bool),
        Some(false)
    );
    let has_unknown = down
        .get("consumers")
        .and_then(JsonVal::as_arr)
        .unwrap()
        .iter()
        .any(|c| c.get("status").and_then(JsonVal::as_str) == Some("unknown"));
    assert!(has_unknown);

    let _ = fs::remove_dir_all(&dir);
}

fn mcp_call(name: &str, args: JsonVal) -> JsonVal {
    let req = JsonVal::obj(vec![
        ("jsonrpc", JsonVal::Str("2.0".to_string())),
        ("id", JsonVal::Int(1)),
        ("method", JsonVal::Str("tools/call".to_string())),
        (
            "params",
            JsonVal::obj(vec![
                ("name", JsonVal::Str(name.to_string())),
                ("arguments", args),
            ]),
        ),
    ]);
    let resp = handle_mcp_request(&req.to_compact_string());
    let text = resp
        .get("result")
        .and_then(|r| r.get("content"))
        .and_then(JsonVal::as_arr)
        .and_then(|a| a.first())
        .and_then(|c| c.get("text"))
        .and_then(JsonVal::as_str)
        .unwrap();
    parse_json(text).unwrap()
}

#[test]
fn mcp_phase2_tools_and_clone_scrub_pii_obligations() {
    let list_req = JsonVal::obj(vec![
        ("jsonrpc", JsonVal::Str("2.0".to_string())),
        ("id", JsonVal::Int(1)),
        ("method", JsonVal::Str("tools/list".to_string())),
    ]);
    let list_resp = handle_mcp_request(&list_req.to_compact_string());
    let names: Vec<String> = list_resp
        .get("result")
        .and_then(|r| r.get("tools"))
        .and_then(JsonVal::as_arr)
        .unwrap()
        .iter()
        .filter_map(|t| t.get("name").and_then(JsonVal::as_str).map(String::from))
        .collect();
    for expected in [
        "mirage_obligate_add",
        "mirage_obligate_list",
        "mirage_obligate_status",
        "mirage_obligate_verify",
        "mirage_diff_histories",
        "mirage_impact",
    ] {
        assert!(
            names.iter().any(|n| n == expected),
            "Missing MCP tool {expected}"
        );
    }

    let dir = temp_world_dir("mcp_phase2");
    let dst = temp_world_dir("mcp_phase2_clone");
    let schema = r#"
record Patient { name: Pii<Str>, age: Int[0..=120] }
"#;
    let brick = r#"
brick label(p: Patient) -> Str {
    redact_pii(p.name)
}
"#;
    cmd_world_init(
        &dir,
        schema,
        &[("Clinic.label".to_string(), brick.to_string())],
    )
    .unwrap();

    let ob = JsonVal::obj(vec![
        ("id", JsonVal::Str("ob_redact".to_string())),
        (
            "title",
            JsonVal::Str("Patient names redact cleanly".to_string()),
        ),
        ("status", JsonVal::Str("provisional".to_string())),
        ("kind", JsonVal::Str("capability".to_string())),
        (
            "trajectory",
            JsonVal::obj(vec![(
                "steps",
                JsonVal::Arr(vec![JsonVal::obj(vec![
                    ("box", JsonVal::Str("Clinic.label".to_string())),
                    (
                        "args",
                        JsonVal::Arr(vec![JsonVal::obj(vec![
                            ("name", JsonVal::Str("Jane Secret".to_string())),
                            ("age", JsonVal::Int(42)),
                        ])]),
                    ),
                ])]),
            )]),
        ),
        (
            "expected_assertion",
            JsonVal::obj(vec![
                ("step", JsonVal::Int(0)),
                ("output_contains", JsonVal::Str("REDACTED".to_string())),
            ]),
        ),
    ]);

    let added = mcp_call(
        "mirage_obligate_add",
        JsonVal::obj(vec![
            ("world_dir", JsonVal::Str(dir.display().to_string())),
            ("obligation_json", JsonVal::Str(ob.to_compact_string())),
        ]),
    );
    assert_eq!(added.get("ok").and_then(JsonVal::as_bool), Some(true));

    let transitioned = mcp_call(
        "mirage_obligate_status",
        JsonVal::obj(vec![
            ("world_dir", JsonVal::Str(dir.display().to_string())),
            ("id", JsonVal::Str("ob_redact".to_string())),
            ("status", JsonVal::Str("authorized".to_string())),
            (
                "rationale",
                JsonVal::Str("HIPAA redaction requirement".to_string()),
            ),
        ]),
    );
    assert_eq!(
        transitioned.get("ok").and_then(JsonVal::as_bool),
        Some(true)
    );

    let verified = mcp_call(
        "mirage_obligate_verify",
        JsonVal::obj(vec![("world_dir", JsonVal::Str(dir.display().to_string()))]),
    );
    assert_eq!(verified.get("ok").and_then(JsonVal::as_bool), Some(true));

    let wal_diff = mcp_call(
        "mirage_diff_histories",
        JsonVal::obj(vec![("world_dir", JsonVal::Str(dir.display().to_string()))]),
    );
    assert_eq!(
        wal_diff.get("equivalent").and_then(JsonVal::as_bool),
        Some(true)
    );

    let cloned = cmd_world_clone(&dir, &dst, true).unwrap();
    assert_eq!(cloned.get("ok").and_then(JsonVal::as_bool), Some(true));
    let cloned_ob_raw = fs::read_to_string(dst.join(".mirage").join("obligations.json")).unwrap();
    assert!(!cloned_ob_raw.contains("Jane Secret"));
    assert!(cloned_ob_raw.contains("SCRUBBED_PII"));

    let _ = fs::remove_dir_all(&dir);
    let _ = fs::remove_dir_all(&dst);
}

#[test]
fn cli_binary_phase2_subcommands_and_exit_codes() {
    let bin = env!("CARGO_BIN_EXE_mirage");
    let dir = temp_world_dir("cli_phase2");
    let schema_path = dir.join("schema.mir");
    let brick_path = dir.join("cafe.mir");
    fs::write(&schema_path, CAFE_SCHEMA).unwrap();
    fs::write(&brick_path, CAFE_PAUSED_BRICK).unwrap();

    let init = std::process::Command::new(bin)
        .args([
            "init",
            dir.to_str().unwrap(),
            schema_path.to_str().unwrap(),
            &format!("Coffee.prepare={}", brick_path.display()),
        ])
        .output()
        .unwrap();
    assert!(init.status.success());

    let ob_path = dir.join("ob.json");
    let ob_json = JsonVal::obj(vec![
        ("id", JsonVal::Str("ob_cli_1".to_string())),
        (
            "title",
            JsonVal::Str("Held drink has pickup_key 0".to_string()),
        ),
        ("status", JsonVal::Str("provisional".to_string())),
        ("kind", JsonVal::Str("capability".to_string())),
        (
            "trajectory",
            JsonVal::obj(vec![(
                "steps",
                JsonVal::Arr(vec![JsonVal::obj(vec![
                    ("box", JsonVal::Str("Coffee.prepare".to_string())),
                    (
                        "args",
                        JsonVal::Arr(vec![
                            JsonVal::Str("Waiting".to_string()),
                            JsonVal::Str("Prepare".to_string()),
                            JsonVal::Int(5),
                        ]),
                    ),
                ])]),
            )]),
        ),
        (
            "expected_assertion",
            JsonVal::obj(vec![
                ("step", JsonVal::Int(0)),
                (
                    "json_path_eq",
                    JsonVal::obj(vec![
                        ("path", JsonVal::Str("pickup_key".to_string())),
                        ("value", JsonVal::Int(0)),
                    ]),
                ),
            ]),
        ),
    ]);
    fs::write(&ob_path, ob_json.to_pretty_string()).unwrap();

    let add = std::process::Command::new(bin)
        .args([
            "obligate",
            "add",
            dir.to_str().unwrap(),
            "--file",
            ob_path.to_str().unwrap(),
        ])
        .output()
        .unwrap();
    assert!(add.status.success());

    let auth = std::process::Command::new(bin)
        .args([
            "obligate",
            "status",
            dir.to_str().unwrap(),
            "ob_cli_1",
            "authorized",
            "--rationale",
            "Owner approves held-ready pickup key zero",
        ])
        .output()
        .unwrap();
    assert!(auth.status.success());

    let verify = std::process::Command::new(bin)
        .args(["obligate", "verify", dir.to_str().unwrap()])
        .output()
        .unwrap();
    assert!(verify.status.success());

    let diff_h = std::process::Command::new(bin)
        .args(["diff-histories", dir.to_str().unwrap()])
        .output()
        .unwrap();
    assert!(diff_h.status.success());

    let impact_path = dir.join("impact.json");
    let impact_json = JsonVal::obj(vec![
        ("capability", JsonVal::Str("pickup.ready".to_string())),
        ("slot", JsonVal::Str("Coffee.prepare".to_string())),
        (
            "consumers",
            JsonVal::Arr(vec![JsonVal::obj(vec![
                ("id", JsonVal::Str("failing_cmd".to_string())),
                ("file", JsonVal::Str("probe.sh".to_string())),
                ("audience", JsonVal::Str("customer".to_string())),
                (
                    "probe",
                    JsonVal::obj(vec![
                        ("kind", JsonVal::Str("command".to_string())),
                        (
                            "argv",
                            JsonVal::Arr(vec![
                                JsonVal::Str("sh".to_string()),
                                JsonVal::Str("-c".to_string()),
                                JsonVal::Str("printf '{\"announced\":true}'".to_string()),
                            ]),
                        ),
                    ]),
                ),
                (
                    "expect",
                    JsonVal::obj(vec![(
                        "json_path_eq",
                        JsonVal::obj(vec![
                            ("path", JsonVal::Str("announced".to_string())),
                            ("value", JsonVal::Bool(false)),
                        ]),
                    )]),
                ),
            ])]),
        ),
    ]);
    fs::write(&impact_path, impact_json.to_pretty_string()).unwrap();

    let impact = std::process::Command::new(bin)
        .args([
            "impact",
            dir.to_str().unwrap(),
            "--manifest",
            impact_path.to_str().unwrap(),
            "--no-z3",
        ])
        .output()
        .unwrap();
    assert!(!impact.status.success());
    let body = parse_json(&String::from_utf8_lossy(&impact.stdout)).unwrap();
    assert_eq!(
        body.get("ship_ready").and_then(JsonVal::as_bool),
        Some(false)
    );

    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn schema_evolution_stages_commits_and_rewinds_while_preserving_obligations() {
    let dir = temp_world_dir("schema_evolve");
    cmd_world_init(
        &dir,
        CAFE_SCHEMA,
        &[("Coffee.prepare".to_string(), CAFE_PAUSED_BRICK.to_string())],
    )
    .unwrap();
    let ob = JsonVal::obj(vec![
        ("id", JsonVal::Str("ob_keep_place".to_string())),
        (
            "title",
            JsonVal::Str("Placing new order moves to Waiting".to_string()),
        ),
        ("status", JsonVal::Str("authorized".to_string())),
        (
            "rationale",
            JsonVal::Str("Core order placement promise".to_string()),
        ),
        ("kind", JsonVal::Str("capability".to_string())),
        (
            "trajectory",
            JsonVal::obj(vec![(
                "steps",
                JsonVal::Arr(vec![JsonVal::obj(vec![
                    ("box", JsonVal::Str("Coffee.prepare".to_string())),
                    (
                        "args",
                        JsonVal::Arr(vec![
                            JsonVal::Str("New".to_string()),
                            JsonVal::Str("Place".to_string()),
                            JsonVal::Int(1),
                        ]),
                    ),
                ])]),
            )]),
        ),
        (
            "expected_assertion",
            JsonVal::obj(vec![
                ("step", JsonVal::Int(0)),
                (
                    "json_path_eq",
                    JsonVal::obj(vec![
                        ("path", JsonVal::Str("phase".to_string())),
                        ("value", JsonVal::Str("Waiting".to_string())),
                    ]),
                ),
            ]),
        ),
    ]);
    cmd_world_obligate_add(&dir, &ob.to_compact_string()).unwrap();

    let v0_status = cmd_world_status(&dir).unwrap();
    let v0_schema_hash = v0_status
        .get("manifest")
        .and_then(|m| m.get("schema_hash"))
        .and_then(JsonVal::as_str)
        .unwrap()
        .to_string();

    let v1_schema = r#"
enum Phase { New, Waiting, Ready, Collected }
enum Action { Place, Prepare, Recall, Collect }
record Decision { accepted: Bool, phase: Phase, pickup_key: Int }
"#;
    let staged = cmd_world_schema(&dir, v1_schema).unwrap();
    let v1_schema_hash = staged
        .get("candidate_schema_hash")
        .and_then(JsonVal::as_str)
        .unwrap()
        .to_string();
    assert_ne!(v0_schema_hash, v1_schema_hash);

    let v1_brick = r#"
brick prepare(current: Phase, action: Action, sequence: Int) -> Decision
    requires sequence > 0
    ensures result.accepted || result.phase == current
{
    let place = current == Phase::New && action == Action::Place;
    let ready = current == Phase::Waiting && action == Action::Prepare;
    let recall = current == Phase::Ready && action == Action::Recall;
    let collect = current == Phase::Ready && action == Action::Collect;
    let next = if (place) { Phase::Waiting } else {
        if (ready) { Phase::Ready } else {
            if (recall) { Phase::Waiting } else {
                if (collect) { Phase::Collected } else { current }
            }
        }
    };
    Decision {
        accepted: place || ready || recall || collect,
        phase: next,
        pickup_key: if (ready) { sequence } else { 0 }
    }
}
"#;
    cmd_world_swap(&dir, "Coffee.prepare", v1_brick, true).unwrap();
    let fuzz_ok = cmd_world_fuzz(&dir, Some(4), None).unwrap();
    assert_eq!(fuzz_ok.get("ok").and_then(JsonVal::as_bool), Some(true));
    cmd_world_commit(&dir).unwrap();

    let committed = cmd_world_status(&dir).unwrap();
    assert_eq!(
        committed
            .get("manifest")
            .and_then(|m| m.get("schema_hash"))
            .and_then(JsonVal::as_str),
        Some(v1_schema_hash.as_str())
    );
    assert_eq!(
        committed
            .get("authorized_obligations_count")
            .and_then(JsonVal::as_i64),
        Some(1)
    );

    cmd_world_rewind(&dir).unwrap();
    let rewound = cmd_world_status(&dir).unwrap();
    assert_eq!(
        rewound
            .get("manifest")
            .and_then(|m| m.get("schema_hash"))
            .and_then(JsonVal::as_str),
        Some(v0_schema_hash.as_str())
    );
    assert_eq!(
        rewound
            .get("authorized_obligations_count")
            .and_then(JsonVal::as_i64),
        Some(1)
    );

    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn obligate_migrate_backfills_additive_defaults_preserves_conflicts_and_validates_schema() {
    let dir = temp_world_dir("ob_migrate");
    let v0_schema = r#"
enum Phase { New, Waiting, Ready, Collected }
enum Action { Place, Prepare, Recall, Collect }
record OrderState { phase: Phase, pickup_key: Int }
record Decision { accepted: Bool, state: OrderState }
"#;
    let v0_brick = r#"
brick step(order: OrderState, action: Action, seq: Int) -> Decision
    requires seq > 0
{
    let place = order.phase == Phase::New && action == Action::Place;
    let prep = order.phase == Phase::Waiting && action == Action::Prepare;
    let rec = order.phase == Phase::Ready && action == Action::Recall;
    let col = order.phase == Phase::Ready && action == Action::Collect;
    let next = if (place) {
        OrderState { phase: Phase::Waiting, pickup_key: 0 }
    } else {
        if (prep) {
            OrderState { phase: Phase::Ready, pickup_key: seq }
        } else {
            if (rec) {
                OrderState { phase: Phase::Waiting, pickup_key: 0 }
            } else {
                if (col) {
                    OrderState { phase: Phase::Collected, pickup_key: 0 }
                } else {
                    order
                }
            }
        }
    };
    Decision { accepted: place || prep || rec || col, state: next }
}
"#;
    cmd_world_init(
        &dir,
        v0_schema,
        &[("Coffee.step".to_string(), v0_brick.to_string())],
    )
    .unwrap();

    let ob_flow = r#"{
        "id": "ob_basic_flow",
        "title": "Place -> Prepare -> Collect succeeds",
        "status": "authorized",
        "rationale": "Core order lifecycle",
        "scope": {"slots": ["Coffee.step"]},
        "kind": "capability",
        "trajectory": {
            "initial_state": {"order": {"phase": "New", "pickup_key": 0}},
            "steps": [
                {"box": "Coffee.step", "state_key": "order", "state_arg_index": 0, "args": ["Place", 1]},
                {"box": "Coffee.step", "state_key": "order", "state_arg_index": 0, "args": ["Prepare", 2]},
                {"box": "Coffee.step", "state_key": "order", "state_arg_index": 0, "args": ["Collect", 3]}
            ]
        },
        "expected_assertion": {"step": 2, "json_path_eq": {"path": "state.phase", "value": "Collected"}}
    }"#;
    let ob_double_recall = r#"{
        "id": "ob_double_recall",
        "title": "Two recalls accepted under v0",
        "status": "authorized",
        "rationale": "Legacy unbounded recall",
        "scope": {"slots": ["Coffee.step"]},
        "kind": "capability",
        "trajectory": {
            "initial_state": {"order": {"phase": "New", "pickup_key": 0}},
            "steps": [
                {"box": "Coffee.step", "state_key": "order", "state_arg_index": 0, "args": ["Place", 1]},
                {"box": "Coffee.step", "state_key": "order", "state_arg_index": 0, "args": ["Prepare", 2]},
                {"box": "Coffee.step", "state_key": "order", "state_arg_index": 0, "args": ["Recall", 3]},
                {"box": "Coffee.step", "state_key": "order", "state_arg_index": 0, "args": ["Prepare", 4]},
                {"box": "Coffee.step", "state_key": "order", "state_arg_index": 0, "args": ["Recall", 5]}
            ]
        },
        "expected_assertion": {"step": 4, "json_path_eq": {"path": "accepted", "value": true}}
    }"#;
    let ob_superseded = r#"{
        "id": "ob_legacy_sup",
        "title": "Old superseded promise",
        "status": "superseded",
        "rationale": "Replaced earlier",
        "scope": {"slots": ["Coffee.step"]},
        "kind": "capability",
        "trajectory": {
            "initial_state": {"order": {"phase": "New", "pickup_key": 0}},
            "steps": [
                {"box": "Coffee.step", "state_key": "order", "state_arg_index": 0, "args": ["Place", 1]}
            ]
        },
        "expected_assertion": {"step": 0, "json_path_eq": {"path": "accepted", "value": true}}
    }"#;
    for raw in [ob_flow, ob_double_recall, ob_superseded] {
        cmd_world_obligate_add(&dir, raw).unwrap();
    }

    let v1_schema = r#"
enum Phase { New, Waiting, Ready, Collected }
enum Action { Place, Prepare, Recall, Collect }
record OrderState { phase: Phase, pickup_key: Int, recall_count: Int[0..=1] }
record Decision { accepted: Bool, state: OrderState }
"#;
    let v1_brick = r#"
brick step(order: OrderState, action: Action, seq: Int) -> Decision
    requires seq > 0
{
    let place = order.phase == Phase::New && action == Action::Place;
    let prep = order.phase == Phase::Waiting && action == Action::Prepare;
    let rec = order.phase == Phase::Ready && action == Action::Recall && order.recall_count == 0;
    let col = order.phase == Phase::Ready && action == Action::Collect;
    let next = if (place) {
        OrderState { phase: Phase::Waiting, pickup_key: 0, recall_count: 0 }
    } else {
        if (prep) {
            OrderState { phase: Phase::Ready, pickup_key: seq, recall_count: order.recall_count }
        } else {
            if (rec) {
                OrderState { phase: Phase::Waiting, pickup_key: 0, recall_count: 1 }
            } else {
                if (col) {
                    OrderState { phase: Phase::Collected, pickup_key: 0, recall_count: order.recall_count }
                } else {
                    order
                }
            }
        }
    };
    Decision { accepted: place || prep || rec || col, state: next }
}
"#;
    cmd_world_schema(&dir, v1_schema).unwrap();
    cmd_world_swap(&dir, "Coffee.step", v1_brick, true).unwrap();

    let pre = cmd_world_obligate_verify(&dir, None, None).unwrap();
    assert_eq!(
        pre.get("authorized_failed").and_then(JsonVal::as_i64),
        Some(2)
    );

    assert!(cmd_world_obligate_migrate(&dir, &["Missing.x=0".to_string()], false).is_err());
    assert!(cmd_world_obligate_migrate(&dir, &["OrderState.nope=0".to_string()], false).is_err());
    assert!(
        cmd_world_obligate_migrate(
            &dir,
            &["OrderState.recall_count=\"bad\"".to_string()],
            false
        )
        .is_err()
    );
    assert!(
        cmd_world_obligate_migrate(&dir, &["OrderState.recall_count=2".to_string()], false)
            .is_err()
    );

    let before_bytes = fs::read(dir.join(".mirage/obligations.json")).unwrap();
    let dry =
        cmd_world_obligate_migrate(&dir, &["OrderState.recall_count=0".to_string()], true).unwrap();
    assert_eq!(dry.get("dry_run").and_then(JsonVal::as_bool), Some(true));
    assert_eq!(dry.get("migrated_count").and_then(JsonVal::as_i64), Some(2));
    assert_eq!(
        dry.get("skipped_superseded").and_then(JsonVal::as_i64),
        Some(1)
    );
    assert_eq!(dry.get("verify_ok").and_then(JsonVal::as_bool), Some(false));
    assert_eq!(
        fs::read(dir.join(".mirage/obligations.json")).unwrap(),
        before_bytes
    );

    let mcp_req = JsonVal::obj(vec![
        ("jsonrpc", JsonVal::Str("2.0".to_string())),
        ("id", JsonVal::Int(41)),
        ("method", JsonVal::Str("tools/call".to_string())),
        (
            "params",
            JsonVal::obj(vec![
                ("name", JsonVal::Str("mirage_obligate_migrate".to_string())),
                (
                    "arguments",
                    JsonVal::obj(vec![
                        ("world_dir", JsonVal::Str(dir.to_string_lossy().to_string())),
                        (
                            "fills",
                            JsonVal::Arr(vec![JsonVal::Str(
                                "OrderState.recall_count=0".to_string(),
                            )]),
                        ),
                    ]),
                ),
            ]),
        ),
    ]);
    let mcp_resp = handle_mcp_request(&mcp_req.to_compact_string());
    let text = mcp_resp
        .get("result")
        .and_then(|r| r.get("content"))
        .and_then(JsonVal::as_arr)
        .and_then(|a| a.first())
        .and_then(|c| c.get("text"))
        .and_then(JsonVal::as_str)
        .unwrap();
    let applied = parse_json(text).unwrap();
    assert_eq!(applied.get("ok").and_then(JsonVal::as_bool), Some(true));
    assert_eq!(
        applied.get("migrated_count").and_then(JsonVal::as_i64),
        Some(2)
    );
    assert_eq!(
        applied.get("skipped_superseded").and_then(JsonVal::as_i64),
        Some(1)
    );
    assert_eq!(
        applied.get("verify_ok").and_then(JsonVal::as_bool),
        Some(false)
    );
    let blocking = applied
        .get("verify")
        .and_then(|v| v.get("blocking_failures"))
        .and_then(JsonVal::as_arr)
        .unwrap();
    assert_eq!(blocking.len(), 1);
    assert_eq!(
        blocking[0].get("id").and_then(JsonVal::as_str),
        Some("ob_double_recall")
    );

    let second =
        cmd_world_obligate_migrate(&dir, &["OrderState.recall_count=0".to_string()], false)
            .unwrap();
    assert_eq!(
        second.get("migrated_count").and_then(JsonVal::as_i64),
        Some(0)
    );

    let listed = cmd_world_obligate_list(&dir, Some("superseded"), None).unwrap();
    let sup_state = listed.get("obligations").and_then(JsonVal::as_arr).unwrap()[0]
        .get("trajectory")
        .and_then(|t| t.get("initial_state"))
        .and_then(|s| s.get("order"))
        .unwrap();
    assert!(sup_state.get("recall_count").is_none());

    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn cli_help_and_two_candidate_diff_histories_without_mutating_world() {
    let bin = env!("CARGO_BIN_EXE_mirage");
    for args in [
        vec!["--help"],
        vec!["-h"],
        vec!["help"],
        vec!["obligate", "migrate", "--help"],
        vec!["diff-histories", "--help"],
    ] {
        let out = std::process::Command::new(bin)
            .args(&args)
            .output()
            .unwrap();
        assert!(out.status.success(), "help failed for {args:?}");
        let stdout = String::from_utf8_lossy(&out.stdout);
        assert!(
            stdout.contains("Usage:"),
            "missing Usage in {args:?}: {stdout}"
        );
    }
    for flag in ["--version", "-V"] {
        let out = std::process::Command::new(bin).arg(flag).output().unwrap();
        assert!(out.status.success(), "version failed for {flag}");
        assert_eq!(
            String::from_utf8_lossy(&out.stdout),
            format!("mirage {}\n", env!("CARGO_PKG_VERSION"))
        );
    }

    let dir = temp_world_dir("diff_alts");
    let schema = r#"
enum Phase { New, Waiting, Ready }
enum Action { Place, Prepare, Recall }
record OrderState { phase: Phase, pickup_key: Int, first_ready_key: Int }
record Decision { accepted: Bool, state: OrderState }
"#;
    let base_brick = r#"
brick step(order: OrderState, action: Action, seq: Int) -> Decision
    requires seq > 0
{
    let place = order.phase == Phase::New && action == Action::Place;
    let prep = order.phase == Phase::Waiting && action == Action::Prepare;
    let next = if (place) {
        OrderState { phase: Phase::Waiting, pickup_key: 0, first_ready_key: 0 }
    } else {
        if (prep) {
            OrderState { phase: Phase::Ready, pickup_key: seq, first_ready_key: seq }
        } else {
            order
        }
    };
    Decision { accepted: place || prep, state: next }
}
"#;
    let alt_keep_priority = r#"
brick step(order: OrderState, action: Action, seq: Int) -> Decision
    requires seq > 0
{
    let place = order.phase == Phase::New && action == Action::Place;
    let prep = order.phase == Phase::Waiting && action == Action::Prepare;
    let rec = order.phase == Phase::Ready && action == Action::Recall;
    let key = if (order.first_ready_key > 0) { order.first_ready_key } else { seq };
    let next = if (place) {
        OrderState { phase: Phase::Waiting, pickup_key: 0, first_ready_key: 0 }
    } else {
        if (prep) {
            OrderState { phase: Phase::Ready, pickup_key: key, first_ready_key: key }
        } else {
            if (rec) {
                OrderState { phase: Phase::Waiting, pickup_key: 0, first_ready_key: order.first_ready_key }
            } else {
                order
            }
        }
    };
    Decision { accepted: place || prep || rec, state: next }
}
"#;
    let alt_back_of_line = r#"
brick step(order: OrderState, action: Action, seq: Int) -> Decision
    requires seq > 0
{
    let place = order.phase == Phase::New && action == Action::Place;
    let prep = order.phase == Phase::Waiting && action == Action::Prepare;
    let rec = order.phase == Phase::Ready && action == Action::Recall;
    let next = if (place) {
        OrderState { phase: Phase::Waiting, pickup_key: 0, first_ready_key: 0 }
    } else {
        if (prep) {
            OrderState { phase: Phase::Ready, pickup_key: seq, first_ready_key: seq }
        } else {
            if (rec) {
                OrderState { phase: Phase::Waiting, pickup_key: 0, first_ready_key: 0 }
            } else {
                order
            }
        }
    };
    Decision { accepted: place || prep || rec, state: next }
}
"#;
    cmd_world_init(
        &dir,
        schema,
        &[("Coffee.step".to_string(), base_brick.to_string())],
    )
    .unwrap();

    let world_before = fs::read(dir.join(".mirage/world.json")).unwrap();
    let spec = r#"{
        "initial_state": {"order": {"phase": "New", "pickup_key": 0, "first_ready_key": 0}},
        "actions": [
            {"box": "Coffee.step", "state_key": "order", "state_arg_index": 0, "args": ["Place", 1]},
            {"box": "Coffee.step", "state_key": "order", "state_arg_index": 0, "args": ["Prepare", 2]},
            {"box": "Coffee.step", "state_key": "order", "state_arg_index": 0, "args": ["Recall", 3]},
            {"box": "Coffee.step", "state_key": "order", "state_arg_index": 0, "args": ["Prepare", 5]}
        ],
        "visible_paths": ["accepted", "state.phase", "state.pickup_key"],
        "max_depth": 5,
        "max_witnesses": 2
    }"#;

    let diff = cmd_world_diff_histories_with_alts(
        &dir,
        Some(spec),
        Some("Coffee.step"),
        &[],
        Some(alt_keep_priority),
        Some(alt_back_of_line),
    )
    .unwrap();
    assert_eq!(
        diff.get("mode").and_then(JsonVal::as_str),
        Some("compare_candidates_bfs")
    );
    assert_eq!(
        diff.get("equivalent").and_then(JsonVal::as_bool),
        Some(false)
    );
    let witnesses = diff.get("witnesses").and_then(JsonVal::as_arr).unwrap();
    assert!(!witnesses.is_empty());
    assert_eq!(
        witnesses[0]
            .get("steps")
            .and_then(JsonVal::as_arr)
            .map(<[JsonVal]>::len),
        Some(4)
    );
    assert_eq!(
        witnesses[0]
            .get("active_visible")
            .and_then(|v| v.get("state.pickup_key"))
            .and_then(JsonVal::as_i64),
        Some(2)
    );
    assert_eq!(
        witnesses[0]
            .get("candidate_visible")
            .and_then(|v| v.get("state.pickup_key"))
            .and_then(JsonVal::as_i64),
        Some(5)
    );
    assert_eq!(
        fs::read(dir.join(".mirage/world.json")).unwrap(),
        world_before
    );

    let spec_path = dir.join("spec.json");
    let a_path = dir.join("alt_a.mir");
    let b_path = dir.join("alt_b.mir");
    fs::write(&spec_path, spec).unwrap();
    fs::write(&a_path, alt_keep_priority).unwrap();
    fs::write(&b_path, alt_back_of_line).unwrap();
    let cli_out = std::process::Command::new(bin)
        .args([
            "diff-histories",
            dir.to_str().unwrap(),
            "--spec",
            spec_path.to_str().unwrap(),
            "--slot",
            "Coffee.step",
            "--alt-a",
            a_path.to_str().unwrap(),
            "--alt-b",
            b_path.to_str().unwrap(),
        ])
        .output()
        .unwrap();
    assert!(cli_out.status.success());
    let cli_json = parse_json(&String::from_utf8_lossy(&cli_out.stdout)).unwrap();
    assert_eq!(
        cli_json.get("equivalent").and_then(JsonVal::as_bool),
        Some(false)
    );
    assert_eq!(
        fs::read(dir.join(".mirage/world.json")).unwrap(),
        world_before
    );

    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn spec_probe_union_merges_distinct_inputs_and_surfaces_recall_priority_ambiguity() {
    let spec_a = r#"{
        "inputs": [
            {"name": "seq", "ty": "Int"},
            {"name": "was_recalled", "ty": "Bool"}
        ],
        "preconditions": [
            {"op": ">", "args": ["seq", 0]}
        ],
        "rules": [
            {"when": true, "allowed_outputs": ["seq"]}
        ]
    }"#;
    let spec_b = r#"{
        "inputs": [
            {"name": "seq", "ty": "Int"},
            {"name": "first_ready_key", "ty": "Int"},
            {"name": "was_recalled", "ty": "Bool"}
        ],
        "preconditions": [
            {"op": ">", "args": ["first_ready_key", 0]},
            {"op": ">", "args": ["seq", "first_ready_key"]}
        ],
        "rules": [
            {"when": "was_recalled", "allowed_outputs": ["first_ready_key"]},
            {"when": {"op": "not", "args": ["was_recalled"]}, "allowed_outputs": ["seq"]}
        ]
    }"#;
    let probed = cmd_spec_probe(spec_a, Some(spec_b)).unwrap();
    assert_eq!(
        probed.get("realizable").and_then(JsonVal::as_bool),
        Some(true)
    );
    assert_eq!(
        probed.get("unambiguous").and_then(JsonVal::as_bool),
        Some(false)
    );
    let questions = probed.get("questions").and_then(JsonVal::as_arr).unwrap();
    assert!(!questions.is_empty());
    let q0 = &questions[0];
    assert_eq!(
        q0.get("inputs")
            .and_then(|i| i.get("was_recalled"))
            .and_then(JsonVal::as_bool),
        Some(true)
    );
    assert_ne!(
        q0.get("output_a").and_then(JsonVal::as_i64),
        q0.get("output_b").and_then(JsonVal::as_i64)
    );

    let bad_ty = r#"{
        "inputs": [{"name": "seq", "ty": "Bool"}],
        "rules": [{"when": true, "allowed_outputs": [1]}]
    }"#;
    let err = cmd_spec_probe(spec_a, Some(bad_ty)).unwrap_err();
    assert_eq!(err.code, "LS003_INPUTS");
}

#[test]
fn owner_lock_blocks_agent_self_authorization_and_gates_impact_until_owner_approves() {
    let dir = temp_world_dir("owner_lock");
    cmd_world_init(
        &dir,
        CAFE_SCHEMA,
        &[("Coffee.prepare".to_string(), CAFE_PAUSED_BRICK.to_string())],
    )
    .unwrap();

    let secret = "daybreak-owner-secret-phase5";
    let locked = cmd_world_obligate_lock_owner(&dir, secret, None).unwrap();
    assert_eq!(
        locked.get("owner_locked").and_then(JsonVal::as_bool),
        Some(true)
    );
    let raw_manifest = fs::read_to_string(dir.join(".mirage/world.json")).unwrap();
    assert!(!raw_manifest.contains(secret));

    let auth_ob = r#"{
        "id": "ob_place",
        "title": "Place moves New to Waiting",
        "status": "authorized",
        "rationale": "Agent trying to self-authorize",
        "scope": {"slots": ["Coffee.prepare"]},
        "kind": "capability",
        "trajectory": {
            "steps": [{"box": "Coffee.prepare", "args": ["New", "Place", 1]}]
        },
        "expected_assertion": {"step": 0, "json_path_eq": {"path": "phase", "value": "Waiting"}}
    }"#;
    let err = cmd_world_obligate_add_with_auth(&dir, auth_ob, None).unwrap_err();
    assert_eq!(err.code, "W020_OWNER_REQUIRED");

    let prov_ob = auth_ob.replace("\"authorized\"", "\"provisional\"");
    let added = cmd_world_obligate_add_with_auth(&dir, &prov_ob, None).unwrap();
    assert_eq!(added.get("ok").and_then(JsonVal::as_bool), Some(true));

    let err_status = cmd_world_obligate_status_with_auth(
        &dir,
        "ob_place",
        "authorized",
        "Agent trying to promote",
        None,
        Some("wrong-token"),
    )
    .unwrap_err();
    assert_eq!(err_status.code, "W020_OWNER_REQUIRED");

    let manifest = JsonVal::obj(vec![
        ("capability", JsonVal::Str("coffee.flow".to_string())),
        ("slot", JsonVal::Str("Coffee.prepare".to_string())),
        (
            "proposal",
            JsonVal::Str("Check owner approval gate".to_string()),
        ),
        ("watched_files", JsonVal::Arr(vec![])),
        ("consumers", JsonVal::Arr(vec![])),
    ]);
    fs::write(dir.join(".mirage/impact.json"), manifest.to_pretty_string()).unwrap();

    let blocked = cmd_world_impact(&dir, None, false, true).unwrap();
    assert_eq!(
        blocked.get("owner_locked").and_then(JsonVal::as_bool),
        Some(true)
    );
    assert_eq!(
        blocked
            .get("pending_owner_approval")
            .and_then(JsonVal::as_bool),
        Some(true)
    );
    assert_eq!(
        blocked.get("ship_ready").and_then(JsonVal::as_bool),
        Some(false)
    );
    assert!(
        blocked
            .get("summary")
            .and_then(JsonVal::as_str)
            .unwrap()
            .contains("1 provisional obligations awaiting owner approval")
    );

    let approved = cmd_world_obligate_status_with_auth(
        &dir,
        "ob_place",
        "authorized",
        "Owner approved",
        None,
        Some(secret),
    )
    .unwrap();
    assert_eq!(
        approved
            .get("obligation")
            .and_then(|o| o.get("status"))
            .and_then(JsonVal::as_str),
        Some("authorized")
    );

    let overwrite_err = cmd_world_obligate_add_with_auth(&dir, &prov_ob, None).unwrap_err();
    assert_eq!(overwrite_err.code, "W020_OWNER_REQUIRED");

    let green = cmd_world_impact(&dir, None, false, true).unwrap();
    assert_eq!(
        green
            .get("pending_owner_approval")
            .and_then(JsonVal::as_bool),
        Some(false)
    );
    assert_eq!(
        green.get("ship_ready").and_then(JsonVal::as_bool),
        Some(true)
    );

    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn spec_probe_signature_emission_and_divergent_vocab_guard() {
    let dir = temp_world_dir("spec_sig");
    let schema_src = r#"
enum Phase { New, Waiting, Ready }
record Ticket { phase: Phase, priority: Int[1..=10], paused: Bool, note: Str }
"#;
    let brick_src = r#"
brick step(ticket: Ticket, seq: Int) -> Int
requires seq >= 0
ensures result >= 0
{
    seq
}
"#;
    cmd_world_init(
        &dir,
        schema_src,
        &[("Desk.step".to_string(), brick_src.to_string())],
    )
    .unwrap();

    let sig = cmd_spec_probe_signature(&dir, "Desk.step").unwrap();
    assert_eq!(sig.get("ok").and_then(JsonVal::as_bool), Some(true));
    let inputs = sig.get("inputs").and_then(JsonVal::as_arr).unwrap();
    let names: Vec<&str> = inputs
        .iter()
        .filter_map(|i| i.get("name").and_then(JsonVal::as_str))
        .collect();
    assert_eq!(
        names,
        vec!["ticket_phase", "ticket_priority", "ticket_paused", "seq"]
    );
    assert_eq!(
        sig.get("enum_legend")
            .and_then(|l| l.get("ticket_phase"))
            .and_then(|p| p.get("Ready"))
            .and_then(JsonVal::as_i64),
        Some(2)
    );
    assert_eq!(
        sig.get("omitted_fields")
            .and_then(JsonVal::as_arr)
            .map(<[JsonVal]>::len),
        Some(1)
    );

    let mcp_sig = mcp_call(
        "mirage_spec_probe_signature",
        JsonVal::obj(vec![
            ("world_dir", JsonVal::Str(dir.to_string_lossy().to_string())),
            ("box", JsonVal::Str("Desk.step".to_string())),
        ]),
    );
    assert_eq!(mcp_sig.get("ok").and_then(JsonVal::as_bool), Some(true));

    let c4_a = r#"{
        "inputs": [{"name": "is_ready", "ty": "Bool"}, {"name": "recall_count", "ty": "Int"}],
        "rules": [{"when": "is_ready", "allowed_outputs": [409]},
                  {"when": {"op": "not", "args": ["is_ready"]}, "allowed_outputs": [200]}]
    }"#;
    let c4_b = r#"{
        "inputs": [{"name": "phase", "ty": "Int"}, {"name": "action", "ty": "Int"}, {"name": "recall_count", "ty": "Int"}],
        "rules": [{"when": {"op": "=", "args": ["action", 3]}, "allowed_outputs": [200]},
                  {"when": {"op": "!=", "args": ["action", 3]}, "allowed_outputs": [409]}]
    }"#;
    let div_err = cmd_spec_probe(c4_a, Some(c4_b)).unwrap_err();
    assert_eq!(div_err.code, "LS005_VOCAB_MISMATCH");
    assert!(div_err.message.contains("only_in_a"));
    assert!(div_err.message.contains("only_in_b"));

    let sig_json = sig.to_compact_string();
    let aligned_a = r#"{
        "inputs": [{"name": "ticket_phase", "ty": "Int"}, {"name": "ticket_paused", "ty": "Bool"}],
        "rules": [
            {"when": {"op": "and", "args": [{"op": "=", "args": ["ticket_phase", 2]}, "ticket_paused"]}, "allowed_outputs": [0]},
            {"when": {"op": "not", "args": [{"op": "and", "args": [{"op": "=", "args": ["ticket_phase", 2]}, "ticket_paused"]}]}, "allowed_outputs": [1]}
        ]
    }"#;
    let aligned_b = r#"{
        "inputs": [{"name": "ticket_phase", "ty": "Int"}, {"name": "ticket_paused", "ty": "Bool"}, {"name": "was_recalled", "ty": "Bool"}],
        "rules": [
            {"when": {"op": "and", "args": [{"op": "=", "args": ["ticket_phase", 2]}, "ticket_paused", "was_recalled"]}, "allowed_outputs": [1]},
            {"when": {"op": "not", "args": [{"op": "and", "args": [{"op": "=", "args": ["ticket_phase", 2]}, "ticket_paused", "was_recalled"]}]}, "allowed_outputs": [0]}
        ]
    }"#;
    let probed =
        cmd_spec_probe_with_signature(aligned_a, Some(aligned_b), Some(&sig_json)).unwrap();
    assert_eq!(
        probed.get("unambiguous").and_then(JsonVal::as_bool),
        Some(false)
    );

    let unrelated = r#"{
        "inputs": [{"name": "totally_other", "ty": "Int"}],
        "rules": [{"when": true, "allowed_outputs": [1]}]
    }"#;
    let un_err = cmd_spec_probe_with_signature(unrelated, None, Some(&sig_json)).unwrap_err();
    assert_eq!(un_err.code, "LS005_VOCAB_MISMATCH");

    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn obligate_review_and_batch_approve_workflow() {
    let dir = temp_world_dir("review_approve");
    cmd_world_init(
        &dir,
        CAFE_SCHEMA,
        &[("Coffee.prepare".to_string(), CAFE_PAUSED_BRICK.to_string())],
    )
    .unwrap();
    let secret = "phase6-owner-key";
    cmd_world_obligate_lock_owner(&dir, secret, None).unwrap();

    let ob1 = r#"{
        "id": "ob_p1",
        "title": "Place moves New to Waiting",
        "status": "provisional",
        "rationale": "Draft 1",
        "scope": {"slots": ["Coffee.prepare"]},
        "kind": "capability",
        "trajectory": {"steps": [{"box": "Coffee.prepare", "args": ["New", "Place", 1]}]},
        "expected_assertion": {"step": 0, "json_path_eq": {"path": "phase", "value": "Waiting"}}
    }"#;
    let ob2 = r#"{
        "id": "ob_p2",
        "title": "Prepare moves Waiting to Ready",
        "status": "provisional",
        "rationale": "Draft 2",
        "scope": {"slots": ["Coffee.prepare"]},
        "kind": "capability",
        "trajectory": {"steps": [{"box": "Coffee.prepare", "args": ["Waiting", "Prepare", 2]}]},
        "expected_assertion": {"step": 0, "json_path_eq": {"path": "phase", "value": "Ready"}}
    }"#;
    cmd_world_obligate_add_with_auth(&dir, ob1, None).unwrap();
    cmd_world_obligate_add_with_auth(&dir, ob2, None).unwrap();

    let rev = cmd_world_obligate_review(&dir, None).unwrap();
    assert_eq!(
        rev.get("owner_locked").and_then(JsonVal::as_bool),
        Some(true)
    );
    assert_eq!(rev.get("pending_count").and_then(JsonVal::as_i64), Some(2));
    let items = rev.get("items").and_then(JsonVal::as_arr).unwrap();
    assert_eq!(items.len(), 2);
    assert_eq!(
        items[0].get("candidate_passed").and_then(JsonVal::as_bool),
        Some(true)
    );
    assert!(
        items[0]
            .get("detail")
            .and_then(|d| d.get("causal_trace"))
            .and_then(JsonVal::as_arr)
            .is_some_and(|t| t.len() == 1)
    );

    let mcp_rev = mcp_call(
        "mirage_obligate_review",
        JsonVal::obj(vec![(
            "world_dir",
            JsonVal::Str(dir.to_string_lossy().to_string()),
        )]),
    );
    assert_eq!(
        mcp_rev.get("pending_count").and_then(JsonVal::as_i64),
        Some(2)
    );

    let no_tok = cmd_world_obligate_approve(&dir, None, "Approved", None).unwrap_err();
    assert_eq!(no_tok.code, "W020_OWNER_REQUIRED");

    let atomic_err = cmd_world_obligate_approve(
        &dir,
        Some(&["ob_p1".to_string(), "ob_missing".to_string()]),
        "Approved",
        Some(secret),
    )
    .unwrap_err();
    assert_eq!(atomic_err.code, "W016_OBLIGATION");
    assert_eq!(
        cmd_world_obligate_review(&dir, None)
            .unwrap()
            .get("pending_count")
            .and_then(JsonVal::as_i64),
        Some(2)
    );

    let partial = cmd_world_obligate_approve(
        &dir,
        Some(&["ob_p1".to_string()]),
        "Owner approved first",
        Some(secret),
    )
    .unwrap();
    assert_eq!(
        partial.get("approved_count").and_then(JsonVal::as_i64),
        Some(1)
    );
    assert_eq!(
        partial
            .get("remaining_provisional_count")
            .and_then(JsonVal::as_i64),
        Some(1)
    );

    let manifest = JsonVal::obj(vec![
        ("capability", JsonVal::Str("coffee.flow".to_string())),
        ("slot", JsonVal::Str("Coffee.prepare".to_string())),
        ("proposal", JsonVal::Str("Review approve gate".to_string())),
        ("watched_files", JsonVal::Arr(vec![])),
        ("consumers", JsonVal::Arr(vec![])),
    ]);
    fs::write(dir.join(".mirage/impact.json"), manifest.to_pretty_string()).unwrap();
    assert_eq!(
        cmd_world_impact(&dir, None, false, true)
            .unwrap()
            .get("ship_ready")
            .and_then(JsonVal::as_bool),
        Some(false)
    );

    let rest = mcp_call(
        "mirage_obligate_approve",
        JsonVal::obj(vec![
            ("world_dir", JsonVal::Str(dir.to_string_lossy().to_string())),
            ("all_provisional", JsonVal::Bool(true)),
            ("rationale", JsonVal::Str("Owner approved rest".to_string())),
            ("owner_token", JsonVal::Str(secret.to_string())),
        ]),
    );
    assert_eq!(
        rest.get("approved_count").and_then(JsonVal::as_i64),
        Some(1)
    );
    assert_eq!(
        rest.get("remaining_provisional_count")
            .and_then(JsonVal::as_i64),
        Some(0)
    );
    assert_eq!(
        rest.get("authorized_count").and_then(JsonVal::as_i64),
        Some(2)
    );
    assert_eq!(
        cmd_world_impact(&dir, None, false, true)
            .unwrap()
            .get("ship_ready")
            .and_then(JsonVal::as_bool),
        Some(true)
    );

    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn init_templates_scaffold_verified_worlds_end_to_end() {
    let bin = env!("CARGO_BIN_EXE_mirage");
    for (tmpl, expected_slot, slot_file) in [
        ("policy", "Policy.step", "policy.mir"),
        ("triage", "Triage.decide", "triage.mir"),
    ] {
        let dir = temp_world_dir(&format!("tmpl_{tmpl}"));
        let init_out = std::process::Command::new(bin)
            .args(["init", "--template", tmpl, dir.to_str().unwrap()])
            .output()
            .unwrap();
        assert!(
            init_out.status.success(),
            "init --template {tmpl} failed: {}",
            String::from_utf8_lossy(&init_out.stdout)
        );
        let init_json = parse_json(&String::from_utf8_lossy(&init_out.stdout)).unwrap();
        assert_eq!(init_json.get("ok"), Some(&JsonVal::Bool(true)));
        assert_eq!(
            init_json.get("slot").and_then(JsonVal::as_str),
            Some(expected_slot)
        );
        assert!(dir.join("mirage/schema.mir").exists());
        assert!(dir.join("mirage").join(slot_file).exists());
        assert!(dir.join("AGENTS.md").exists());

        let impact = cmd_world_impact(&dir, None, false, true).unwrap();
        assert_eq!(
            impact.get("ship_ready"),
            Some(&JsonVal::Bool(true)),
            "template {tmpl} impact not ship_ready: {}",
            impact.to_pretty_string()
        );
        assert_eq!(impact.get("z3_ok"), Some(&JsonVal::Bool(true)));
        assert_eq!(
            impact
                .get("stale_files")
                .and_then(JsonVal::as_arr)
                .map(<[JsonVal]>::len),
            Some(0)
        );

        let combined = format!(
            "{}\n{}",
            fs::read_to_string(dir.join("mirage/schema.mir")).unwrap(),
            fs::read_to_string(dir.join("mirage").join(slot_file)).unwrap()
        );
        let audited = mirage_cli::commands::cmd_check(&combined, true, true, false).unwrap();
        assert_eq!(audited.get("ok"), Some(&JsonVal::Bool(true)));

        let sig = mirage_cli::commands::cmd_spec_probe_signature(&dir, expected_slot).unwrap();
        assert_eq!(sig.get("ok"), Some(&JsonVal::Bool(true)));

        let dup = std::process::Command::new(bin)
            .args(["init", &format!("--template={tmpl}"), dir.to_str().unwrap()])
            .output()
            .unwrap();
        assert!(!dup.status.success());
        let dup_json = parse_json(&String::from_utf8_lossy(&dup.stdout)).unwrap();
        assert_eq!(
            dup_json.get("code").and_then(JsonVal::as_str),
            Some("IO010_EXISTS")
        );
        let _ = fs::remove_dir_all(&dir);
    }

    let mcp_dir = temp_world_dir("tmpl_mcp_triage");
    let mcp_res = mcp_call(
        "mirage_world_init",
        JsonVal::obj(vec![
            (
                "world_dir",
                JsonVal::Str(mcp_dir.to_string_lossy().to_string()),
            ),
            ("template", JsonVal::Str("triage".to_string())),
        ]),
    );
    assert_eq!(mcp_res.get("ok"), Some(&JsonVal::Bool(true)));
    assert_eq!(
        cmd_world_impact(&mcp_dir, None, false, true)
            .unwrap()
            .get("ship_ready"),
        Some(&JsonVal::Bool(true))
    );
    let _ = fs::remove_dir_all(&mcp_dir);
}
