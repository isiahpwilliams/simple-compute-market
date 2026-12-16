//! Client for the credits service's middleware-facing surface.
//!
//! Thin wrapper over `verify` / `consume` / `consume-batch`. All
//! verification and accounting authority lives in the service; this only
//! shapes requests and classifies responses into the small result vocab
//! the gate dispatches on. The gate depends on the [`TokensApi`] trait,
//! so the conformance harness can drive the real [`TokensClient`]
//! against an in-process server (mirroring Python's `httpx.MockTransport`).

use std::collections::hash_map::RandomState;
use std::future::Future;
use std::hash::{BuildHasher, Hasher};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::Duration;

pub use ethnum::U256;
use serde_json::{json, Value};

// Service reason vocabulary (mirrors services.keys_service constants).
pub const KEY_NOT_FOUND: &str = "key_not_found";
pub const KEY_REVOKED: &str = "key_revoked";
pub const INSUFFICIENT_CREDITS: &str = "insufficient_credits";

#[derive(Clone, Debug)]
pub struct VerifyResult {
    pub valid: bool,
    pub status: Option<String>,
    pub balance: U256,
}

/// A consumption's result, or its refusal; `balance` is `None` when a refusal
/// stated no amount or named no reason, or when there was no readable answer.
#[derive(Clone, Debug)]
pub struct ConsumeResult {
    pub ok: bool,
    pub balance: Option<U256>,
    pub consumed: U256,
    pub duplicate: bool,
    /// Set when `ok` is false.
    pub reason: Option<String>,
}

#[derive(Clone, Debug)]
pub struct ConsumeItem {
    pub key_id: String,
    pub amount: U256,
    pub idempotency_key: String,
}

/// The slice of the credits service the gate depends on. [`TokensClient`]
/// implements it over HTTP; tests provide a fake. Methods return
/// `impl Future + Send` so the gate's futures stay `Send` for the tower
/// adapter.
pub trait TokensApi: Send + Sync {
    fn verify(&self, key_id: &str, secret: &str) -> impl Future<Output = VerifyResult> + Send;
    fn consume(
        &self,
        key_id: &str,
        amount: U256,
        idempotency_key: Option<&str>,
    ) -> impl Future<Output = ConsumeResult> + Send;
    fn consume_batch(
        &self,
        items: &[ConsumeItem],
    ) -> impl Future<Output = Vec<ConsumeResult>> + Send;
}

// The api family's rule for an amount -- a balance, a consumed amount, a
// charge: a JSON integer while it lies within 2^53 - 1, which every JSON
// reader holds exactly, and decimal-digit text beyond it. Either form is read
// exactly into a `U256`, so every amount of the family's uint256 domain is
// carried; a fraction, a sign, an exponent, or a value beyond 2^256 - 1 is
// refused rather than rounded or truncated.
const MAX_SAFE: U256 = U256::new((1 << 53) - 1);

/// `value` as an exact amount, an absent one zero, as the reference gate reads
/// it; `None` where it is not an amount the port can carry.
fn read_amount(value: Option<&Value>) -> Option<U256> {
    match value {
        None | Some(Value::Null) => Some(U256::ZERO),
        Some(Value::Number(n)) => n.as_u64().map(U256::from),
        Some(Value::String(text))
            if (1..=78).contains(&text.len()) && text.bytes().all(|b| b.is_ascii_digit()) =>
        {
            U256::from_str_radix(text, 10).ok()
        }
        Some(_) => None,
    }
}

/// The balance a refusal states, or `None` where it states no amount. An
/// omitted or unreadable balance states nothing, so it is carried as absent
/// rather than read as `0`, which would state a balance the service never
/// gave; the refusal itself still stands, settled by its reason.
fn refusal_balance(value: Option<&Value>) -> Option<U256> {
    match value? {
        Value::Null => None,
        stated => read_amount(Some(stated)),
    }
}

/// `value` as the service reads it: a JSON integer within 2^53 - 1, text beyond.
pub(crate) fn wire_amount(value: U256) -> Value {
    if value <= MAX_SAFE {
        json!(value.as_u64())
    } else {
        Value::String(value.to_string())
    }
}

const fn denied() -> VerifyResult {
    VerifyResult {
        valid: false,
        status: None,
        balance: U256::ZERO,
    }
}

fn batch_unavailable() -> ConsumeResult {
    ConsumeResult {
        ok: false,
        balance: None,
        consumed: U256::ZERO,
        duplicate: false,
        reason: Some("batch_unavailable".to_string()),
    }
}

/// One consume result read from an answer's object, `None` where a success's
/// amounts cannot be carried. A refusal is read whatever its balance: one
/// naming no reason fails closed as `insufficient_credits` and states no
/// balance, since the service refused nothing it named.
fn read_result(data: &Value, ok: bool, named: Option<String>) -> Option<ConsumeResult> {
    Some(if ok {
        ConsumeResult {
            ok: true,
            balance: Some(read_amount(data.get("balance"))?),
            consumed: read_amount(data.get("consumed"))?,
            duplicate: data.get("duplicate").and_then(Value::as_bool).unwrap_or(false),
            reason: None,
        }
    } else {
        ConsumeResult {
            ok: false,
            balance: named.as_ref().and_then(|_| refusal_balance(data.get("balance"))),
            consumed: U256::ZERO,
            duplicate: false,
            reason: Some(named.unwrap_or_else(|| INSUFFICIENT_CREDITS.to_string())),
        }
    })
}

fn as_string(value: Option<&Value>) -> Option<String> {
    value.and_then(|v| v.as_str()).map(str::to_string)
}

/// Calls the credits service for one gated app over a pooled
/// `reqwest::Client`.
pub struct TokensClient {
    base: String,
    admin_key: String,
    http: reqwest::Client,
}

impl TokensClient {
    pub fn new(service_url: &str, admin_key: &str, timeout_seconds: f64) -> Self {
        let http = reqwest::Client::builder()
            .timeout(Duration::from_secs_f64(timeout_seconds.max(0.001)))
            .build()
            .expect("reqwest client");
        Self {
            base: service_url.trim_end_matches('/').to_string(),
            admin_key: admin_key.to_string(),
            http,
        }
    }

    /// POST and return `(status, json_body)`; `None` on a transport
    /// error. A missing/invalid body parses to `Null`, which the
    /// callers treat as an empty object.
    async fn post(&self, path: &str, body: Value) -> Option<(u16, Value)> {
        let url = format!("{}{}", self.base, path);
        let mut req = self.http.post(&url).json(&body);
        if !self.admin_key.is_empty() {
            req = req.header("X-Admin-Key", &self.admin_key);
        }
        match req.send().await {
            Ok(resp) => {
                let status = resp.status().as_u16();
                let value = resp.json::<Value>().await.unwrap_or(Value::Null);
                Some((status, value))
            }
            Err(_) => None,
        }
    }
}

impl TokensApi for TokensClient {
    async fn verify(&self, key_id: &str, secret: &str) -> VerifyResult {
        match self
            .post(&format!("/api/v1/keys/{key_id}/verify"), json!({ "secret": secret }))
            .await
        {
            // An answer whose balance cannot be carried exactly says
            // nothing reliable about the key, so the gate denies.
            Some((200, data)) => match read_amount(data.get("balance")) {
                Some(balance) => VerifyResult {
                    valid: data.get("valid").and_then(Value::as_bool).unwrap_or(false),
                    status: as_string(data.get("status")),
                    balance,
                },
                None => denied(),
            },
            // Auth/transport problems are treated as "not valid" — the
            // gate denies rather than failing open.
            _ => denied(),
        }
    }

    async fn consume(
        &self,
        key_id: &str,
        amount: U256,
        idempotency_key: Option<&str>,
    ) -> ConsumeResult {
        // The service requires an idempotency key on every consumption, by
        // which it recognises a repeat; one is minted where the caller gives
        // none.
        let idem = idempotency_key
            .map(str::to_owned)
            .unwrap_or_else(fresh_idempotency_key);
        let body = json!({ "amount": wire_amount(amount), "idempotency_key": idem });
        let (status, data) = self
            .post(&format!("/api/v1/keys/{key_id}/consume"), body)
            .await
            .unwrap_or((0, Value::Null));
        let ok = status == 200 && data.get("ok").and_then(Value::as_bool).unwrap_or(false);
        // Refusals carry {error: reason, balance: B}; a success whose amounts
        // cannot be read fails closed, stating no balance, as an answer the
        // gate cannot read does.
        let named = as_string(data.get("error")).or_else(|| as_string(data.get("reason")));
        read_result(&data, ok, named).unwrap_or_else(|| ConsumeResult {
            ok: false,
            balance: None,
            consumed: U256::ZERO,
            duplicate: false,
            reason: Some(INSUFFICIENT_CREDITS.to_string()),
        })
    }

    async fn consume_batch(&self, items: &[ConsumeItem]) -> Vec<ConsumeResult> {
        let payload: Vec<Value> = items
            .iter()
            .map(|i| {
                json!({
                    "key_id": i.key_id,
                    "amount": wire_amount(i.amount),
                    "idempotency_key": i.idempotency_key,
                })
            })
            .collect();
        match self
            .post("/api/v1/keys/consume-batch", json!({ "items": payload }))
            .await
        {
            Some((200, data)) => {
                let results = data
                    .get("results")
                    .and_then(Value::as_array)
                    .cloned()
                    .unwrap_or_default();
                results
                    .iter()
                    .map(|r| {
                        let ok = r.get("ok").and_then(Value::as_bool).unwrap_or(false);
                        let named = as_string(r.get("reason")).or_else(|| as_string(r.get("error")));
                        // An item whose amounts cannot be read is reported
                        // unavailable, as an item of a flush the service did
                        // not answer is.
                        read_result(r, ok, named).unwrap_or_else(batch_unavailable)
                    })
                    .collect()
            }
            // The whole flush failed at the transport/auth layer; report
            // every item as a soft failure so the caller can retry.
            _ => items.iter().map(|_| batch_unavailable()).collect(),
        }
    }
}

/// A fresh idempotency key, unique per call: a per-process random seed, the
/// time of the call and a counter.
fn fresh_idempotency_key() -> String {
    static COUNTER: AtomicU64 = AtomicU64::new(0);
    let mut hasher = RandomState::new().build_hasher();
    hasher.write_u128(
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|elapsed| elapsed.as_nanos())
            .unwrap_or_default(),
    );
    format!("{:016x}{:x}", hasher.finish(), COUNTER.fetch_add(1, Ordering::Relaxed))
}

#[cfg(test)]
mod tests {
    use super::*;

    // 2^128, the first amount beyond a `u128`, and 2^256 - 1, the last of the
    // family's uint256 domain, and 2^256, the first beyond it.
    const TWO_POW_128: &str = "340282366920938463463374607431768211456";
    const UINT256_MAX: &str =
        "115792089237316195423570985008687907853269984665640564039457584007913129639935";
    const TWO_POW_256: &str =
        "115792089237316195423570985008687907853269984665640564039457584007913129639936";

    #[test]
    fn a_balance_beyond_2_53_is_read_exactly_from_its_text() {
        let answer = json!({ "balance": "9007199254740993" });
        assert_eq!(
            read_amount(answer.get("balance")),
            Some(U256::new(9_007_199_254_740_993))
        );
    }

    #[test]
    fn every_amount_of_the_uint256_domain_is_read_exactly() {
        assert_eq!(
            read_amount(Some(&json!(TWO_POW_128))),
            Some(U256::new(u128::MAX) + 1)
        );
        assert_eq!(read_amount(Some(&json!(UINT256_MAX))), Some(U256::MAX));
    }

    #[test]
    fn an_integer_or_an_absent_amount_is_read() {
        assert_eq!(read_amount(Some(&json!(2))), Some(U256::new(2)));
        assert_eq!(read_amount(Some(&Value::Null)), Some(U256::ZERO));
        assert_eq!(read_amount(None), Some(U256::ZERO));
    }

    #[test]
    fn an_amount_the_port_cannot_carry_is_refused() {
        for value in [
            json!(1.5),
            json!(-1),
            json!("1.5"),
            json!("-1"),
            json!("+1"),
            json!("1e3"),
            json!(" 1"),
            json!(""),
            json!(true),
            json!(TWO_POW_256),
            json!(UINT256_MAX.to_string() + "0"),
        ] {
            assert_eq!(read_amount(Some(&value)), None, "{value}");
        }
    }

    #[test]
    fn a_charge_is_written_as_an_integer_within_2_53_and_as_text_beyond() {
        assert_eq!(wire_amount(U256::new(2)), json!(2));
        assert_eq!(wire_amount(MAX_SAFE), json!(9_007_199_254_740_991_u64));
        assert_eq!(wire_amount(MAX_SAFE + 1), json!("9007199254740992"));
        assert_eq!(
            wire_amount(U256::new(10_000_000_000_000_000)),
            json!("10000000000000000")
        );
        assert_eq!(wire_amount(U256::new(u128::MAX) + 1), json!(TWO_POW_128));
        assert_eq!(wire_amount(U256::MAX), json!(UINT256_MAX));
    }

    #[test]
    fn a_result_with_an_amount_it_cannot_carry_is_no_result() {
        let unreadable = json!({ "ok": true, "consumed": 1, "balance": "x" });
        assert!(read_result(&unreadable, true, None).is_none());
        let overflowing = json!({ "ok": true, "consumed": 1, "balance": TWO_POW_256 });
        assert!(read_result(&overflowing, true, None).is_none());
        let readable = json!({ "ok": true, "consumed": 1, "balance": UINT256_MAX });
        let result = read_result(&readable, true, None).expect("readable");
        assert_eq!((result.balance, result.consumed), (Some(U256::MAX), U256::ONE));
    }

    #[test]
    fn a_refusal_states_a_balance_beyond_2_53_exactly_and_an_unreadable_one_as_none() {
        let named = || Some(INSUFFICIENT_CREDITS.to_string());
        let beyond = json!({ "error": "insufficient_credits", "balance": "9007199254740993" });
        let read = read_result(&beyond, false, named()).expect("a refusal is read");
        assert_eq!((read.ok, read.balance), (false, Some(U256::new(9_007_199_254_740_993))));
        let top = json!({ "error": "insufficient_credits", "balance": UINT256_MAX });
        let read = read_result(&top, false, named()).expect("a refusal is read");
        assert_eq!(read.balance, Some(U256::MAX));
        let unreadable = json!({ "error": "insufficient_credits", "balance": "x" });
        let read = read_result(&unreadable, false, named()).expect("a refusal is read");
        assert_eq!((read.reason.as_deref(), read.balance), (Some(INSUFFICIENT_CREDITS), None));
    }
}
