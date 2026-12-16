//! The client's reading of a consume refusal's balance: carried when the
//! service states an amount, as a JSON integer or as decimal-digit text up
//! to 2^256 - 1, absent otherwise, through the real
//! `TokensClient` over HTTP, on both the single and the batched consume.

use arkhai_apicredits_middleware::client::{ConsumeItem, TokensApi};
use arkhai_apicredits_middleware::{TokensClient, U256};
use axum::http::StatusCode;
use axum::{Json, Router};
use serde_json::{json, Value};

/// A service answering every request `status` with `body`; its base URL.
async fn answering(status: u16, body: Value) -> String {
    let app = Router::new().fallback(move || {
        let body = body.clone();
        async move { (StatusCode::from_u16(status).unwrap(), Json(body)) }
    });
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let addr = listener.local_addr().unwrap();
    tokio::spawn(async move {
        axum::serve(listener, app).await.unwrap();
    });
    format!("http://{addr}")
}

#[tokio::test]
async fn a_refusal_carries_its_balance_only_when_it_states_an_amount() {
    let n = |value: u128| Some(U256::new(value));
    let cases = [
        (json!({ "balance": 3 }), n(3)),
        (json!({ "balance": 0 }), n(0)),
        (json!({}), None),
        (json!({ "balance": null }), None),
        (json!({ "balance": "3" }), n(3)),
        (json!({ "balance": "9007199254740993" }), n(9_007_199_254_740_993)),
        (json!({ "balance": "340282366920938463463374607431768211456" }), Some(U256::new(u128::MAX) + 1)),
        (json!({ "balance": U256::MAX.to_string() }), Some(U256::MAX)),
        (json!({ "balance": U256::MAX.to_string() + "0" }), None),
        (json!({ "balance": "x" }), None),
        (json!({ "balance": 2.5 }), None),
        (json!({ "balance": 3.0 }), None),
        (json!({ "balance": true }), None),
        (json!({ "balance": -1 }), None),
    ];
    for (stated, balance) in cases {
        let mut refusal = json!({ "error": "insufficient_credits" });
        let mut item = json!({ "ok": false, "reason": "insufficient_credits" });
        if let Some(value) = stated.get("balance") {
            refusal["balance"] = value.clone();
            item["balance"] = value.clone();
        }
        let single = TokensClient::new(&answering(402, refusal).await, "", 10.0)
            .consume("ak_live", U256::ONE, Some("i-1"))
            .await;
        let batched = TokensClient::new(&answering(200, json!({ "results": [item] })).await, "", 10.0)
            .consume_batch(&[ConsumeItem {
                key_id: "ak_live".to_string(),
                amount: U256::ONE,
                idempotency_key: "i-1".to_string(),
            }])
            .await;

        assert_eq!(
            (single.ok, single.reason.as_deref(), single.balance),
            (false, Some("insufficient_credits"), balance),
            "{stated}"
        );
        assert_eq!(batched.len(), 1, "{stated}");
        assert_eq!(
            (batched[0].ok, batched[0].reason.as_deref(), batched[0].balance),
            (false, Some("insufficient_credits"), balance),
            "{stated}"
        );
    }
}

#[tokio::test]
async fn an_answer_naming_no_reason_states_no_balance() {
    let single = TokensClient::new(&answering(500, json!({ "balance": 3 })).await, "", 10.0)
        .consume("ak_live", U256::ONE, Some("i-1"))
        .await;
    let batched = TokensClient::new(
        &answering(200, json!({ "results": [{ "ok": false, "balance": 3 }] })).await,
        "",
        10.0,
    )
    .consume_batch(&[ConsumeItem {
        key_id: "ak_live".to_string(),
        amount: U256::ONE,
        idempotency_key: "i-1".to_string(),
    }])
    .await;

    assert_eq!((single.reason.as_deref(), single.balance), (Some("insufficient_credits"), None));
    assert_eq!(
        (batched[0].reason.as_deref(), batched[0].balance),
        (Some("insufficient_credits"), None)
    );
}
