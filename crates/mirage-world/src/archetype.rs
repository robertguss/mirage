use std::collections::{BTreeMap, BTreeSet};

#[derive(Debug, Clone)]
pub struct LedgerStateCheck {
    pub initial_total_cents: i64,
    pub balances: BTreeMap<String, i64>,
    pub platform_fees: i64,
    pub reserve_pool: i64,
    pub seen_txs: BTreeSet<String>,
}

pub fn check_ledger_universal_laws(
    state: &LedgerStateCheck,
    tx_id: &str,
    was_already_seen: bool,
    status: &str,
    seller_payout: i64,
) -> Option<&'static str> {
    if seller_payout < 0 {
        return Some("INV_NO_NEGATIVE_PAYOUT");
    }
    for &bal in state.balances.values() {
        if bal < 0 {
            return Some("INV_NO_NEGATIVE_BALANCE");
        }
    }
    if state.platform_fees < 0 || state.reserve_pool < 0 {
        return Some("INV_NO_NEGATIVE_POOL");
    }
    let sum_bals: i64 = state.balances.values().sum();
    if sum_bals + state.platform_fees + state.reserve_pool != state.initial_total_cents {
        return Some("INV_LEDGER_MONEY_CONSERVED");
    }
    if was_already_seen && status == "Settled" {
        return Some("INV_IDEMPOTENT_RETRY");
    }
    if status == "Settled" && !state.seen_txs.contains(tx_id) {
        return Some("INV_SETTLED_TX_NOT_RECORDED");
    }
    None
}

#[derive(Debug, Clone)]
pub struct QueueStateCheck {
    pub total_enqueued: usize,
    pub pending: Vec<String>,
    pub delivered: Vec<String>,
    pub dead_letter: Vec<String>,
    pub max_queue: usize,
}

pub fn check_queue_universal_laws(q: &QueueStateCheck) -> Option<&'static str> {
    if q.pending.len() > q.max_queue {
        return Some("INV_QUEUE_BOUNDED");
    }
    if q.pending.len() + q.delivered.len() + q.dead_letter.len() != q.total_enqueued {
        return Some("INV_QUEUE_ITEM_CONSERVED");
    }
    let mut dl_seen = BTreeSet::new();
    for id in &q.dead_letter {
        if !dl_seen.insert(id) {
            return Some("INV_NO_DUP_DEADLETTER");
        }
    }
    None
}
