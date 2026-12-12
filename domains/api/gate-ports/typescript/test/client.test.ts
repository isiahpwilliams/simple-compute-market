/**
 * The client's reading of a consume refusal's balance: carried when the
 * service states a whole number, absent otherwise, through the real
 * `TokensClient` over an injected `fetch`.
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { TokensClient } from "../src/client.ts";

/** A client whose every call is answered `status` with `body`. */
function answering(status: number, body: unknown): TokensClient {
  const fetchFn = (async () =>
    new Response(JSON.stringify(body), {
      status,
      headers: { "content-type": "application/json" },
    })) as typeof fetch;
  return new TokensClient({ serviceUrl: "http://svc", fetchFn });
}

const REFUSALS: [string, Record<string, unknown>, number | null][] = [
  ["whole", { balance: 3 }, 3],
  ["zero", { balance: 0 }, 0],
  ["absent", {}, null],
  ["null", { balance: null }, null],
  ["text", { balance: "3" }, null],
  ["zero fraction", { balance: 3.0 }, 3],
  ["fraction", { balance: 2.5 }, null],
  ["boolean", { balance: true }, null],
  ["negative", { balance: -1 }, null],
];

for (const [label, refusal, balance] of REFUSALS) {
  test(`a refusal carries its balance only when it states a whole number (${label})`, async () => {
    const single = await answering(402, { error: "insufficient_credits", ...refusal }).consume(
      "ak_live",
      1,
    );
    const [batched] = await answering(200, {
      results: [{ ok: false, reason: "insufficient_credits", ...refusal }],
    }).consumeBatch([{ key_id: "ak_live", amount: 1, idempotency_key: "i-1" }]);

    assert.deepEqual([single.ok, single.reason, single.balance], [false, "insufficient_credits", balance]);
    assert.deepEqual([batched.ok, batched.reason, batched.balance], [false, "insufficient_credits", balance]);
  });
}

test("an answer naming no reason states no balance", async () => {
  const single = await answering(500, { balance: 3 }).consume("ak_live", 1);
  const [batched] = await answering(200, { results: [{ ok: false, balance: 3 }] }).consumeBatch([
    { key_id: "ak_live", amount: 1, idempotency_key: "i-1" },
  ]);

  assert.deepEqual([single.reason, single.balance], ["insufficient_credits", null]);
  assert.deepEqual([batched.reason, batched.balance], ["insufficient_credits", null]);
});
