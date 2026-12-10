use escrow_vault_a0::dispatch::{build_state_summary, dispatch_api};
use escrow_vault_a0::http::HttpRequest;
use escrow_vault_a0::state::genesis_state;
use proptest::prelude::*;
use serde_json::json;
use std::collections::BTreeMap;

fn mk_req(method: &str, path: &str, token: &str, body: serde_json::Value) -> HttpRequest {
    let mut headers = BTreeMap::new();
    headers.insert("x-token".to_string(), token.to_string());
    HttpRequest {
        method: method.to_string(),
        path: path.to_string(),
        query: BTreeMap::new(),
        headers,
        body: body.to_string(),
    }
}

proptest! {
    #[test]
    fn prop_v1_ledger_conservation_and_non_negative_balances(
        amounts in prop::collection::vec(-5000i64..20000i64, 1..8)
    ) {
        let mut st = genesis_state();
        for (i, amt) in amounts.iter().enumerate() {
            let req = mk_req(
                "POST",
                "/api/vaults/vault_a1/transfer",
                "tok_a1_member",
                json!({
                    "tx_id": format!("pt_{i}"),
                    "to_vault": "vault_a_treasury",
                    "amount": amt,
                    "now_ms": 1100 + (i as i64) * 10
                }),
            );
            let _ = dispatch_api(&mut st, &req);
            let summary = build_state_summary(&st);
            prop_assert_eq!(summary["total_money"].as_i64(), Some(250_000));
            prop_assert!(summary["platform_fees"].as_i64().unwrap() >= 0);
            for (_, v) in summary["vaults"].as_object().unwrap() {
                prop_assert!(v["balance"].as_i64().unwrap() >= 0);
            }
        }
    }

    #[test]
    fn prop_v1_transfer_idempotency(amt in 100i64..15000i64) {
        let mut st = genesis_state();
        let req = mk_req(
            "POST",
            "/api/vaults/vault_a1/transfer",
            "tok_a1_member",
            json!({"tx_id": "idem_1", "to_vault": "vault_a_treasury", "amount": amt, "now_ms": 1100}),
        );
        let r1 = dispatch_api(&mut st, &req);
        prop_assert_eq!(r1.status, 200);
        let bal_after_1 = st.vault.vaults["vault_a1"].balance;
        let r2 = dispatch_api(&mut st, &req);
        prop_assert_eq!(r2.status, 200);
        prop_assert_eq!(st.vault.vaults["vault_a1"].balance, bal_after_1);
        prop_assert_eq!(build_state_summary(&st)["total_money"].as_i64(), Some(250_000));
    }
}
