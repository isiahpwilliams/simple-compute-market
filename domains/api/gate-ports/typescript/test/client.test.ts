/**
 * The client's reading and writing of amounts, through its injectable
 * `fetch`: a balance or consumed amount is read exactly from a JSON integer's
 * digits or decimal-digit text, any other number or text is refused rather
 * than rounded, and a charge is sent as a JSON integer within 2^53 - 1 and
 * as text beyond. A consume refusal's balance is carried when the service
 * states an amount, and absent otherwise.
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { TokensClient, type FetchFn } from "../src/client.ts";
import { gateConfigFromEnv } from "../src/config.ts";

/** A client whose service answers every request with `answer` and records each body sent. */
function clientAnswering(answer: string, status = 200): { client: TokensClient; sent: string[] } {
  const sent: string[] = [];
  const fetchFn: FetchFn = async (_url, init) => {
    sent.push(String(init?.body));
    return new Response(answer, { status });
  };
  return { client: new TokensClient({ serviceUrl: "http://svc", fetchFn }), sent };
}

test("a balance beyond 2^53 is read exactly from its text", async () => {
  const { client } = clientAnswering('{"valid":true,"status":"active","balance":"9007199254740993"}');

  const verify = await client.verify("ak_live", "ak_live.s");

  assert.deepEqual(verify, { valid: true, status: "active", balance: 9007199254740993n });
});

for (const balance of [2n ** 128n, 2n ** 256n - 1n]) {
  test(`a balance of ${balance}, within the uint256 domain, is read exactly`, async () => {
    const { client } = clientAnswering(`{"valid":true,"status":"active","balance":"${balance}"}`);

    assert.equal((await client.verify("ak_live", "ak_live.s")).balance, balance);
  });
}

test("a JSON integer beyond 2^53 is read exactly from its digits", async () => {
  const { client } = clientAnswering('{"valid":true,"status":"active","balance":9007199254740993}');

  assert.equal((await client.verify("ak_live", "ak_live.s")).balance, 9007199254740993n);
});

test("a consumption's amounts are read exactly from either form", async () => {
  const { client } = clientAnswering('{"ok":true,"consumed":1,"balance":"99990000000000000000"}');

  const result = await client.consume("ak_live", 1n, "idem-1");

  assert.equal(result.balance, 99990000000000000000n);
  assert.equal(result.consumed, 1n);
});

test("a charge is sent as an integer within 2^53 - 1 and as text beyond", async () => {
  const { client, sent } = clientAnswering('{"ok":true,"consumed":0,"balance":0}');

  await client.consume("ak_live", 2n, "idem-small");
  await client.consume("ak_live", 10000000000000000n, "idem-large");

  assert.match(sent[0], /"amount":2,/);
  assert.match(sent[1], /"amount":"10000000000000000",/);
});

test("a batched charge is sent by the same rule", async () => {
  const { client, sent } = clientAnswering('{"results":[]}');

  await client.consumeBatch([
    { key_id: "ak_live", amount: 2n ** 53n - 1n, idempotency_key: "a" },
    { key_id: "ak_live", amount: 2n ** 53n, idempotency_key: "b" },
  ]);

  const items = (JSON.parse(sent[0]) as { items: { amount: unknown }[] }).items;
  assert.deepEqual(items.map((item) => item.amount), [9007199254740991, "9007199254740992"]);
});

for (const balance of ["1e3", "5.0", "-0", "1.5", "-1", '"1.5"', '"-1"', '"1e3"', '" 1"', "true", `"${2n ** 256n}"`]) {
  test(`a verify answering the balance ${balance} denies the key`, async () => {
    const { client } = clientAnswering(`{"valid":true,"status":"active","balance":${balance}}`);

    assert.deepEqual(await client.verify("ak_live", "ak_live.s"), { valid: false, status: null, balance: 0n });
  });
}

test("a consumption answering an amount it cannot carry fails closed", async () => {
  const { client } = clientAnswering('{"ok":true,"consumed":1,"balance":1e3}');

  const result = await client.consume("ak_live", 1n, "idem-1");

  assert.deepEqual(result, { ok: false, balance: null, consumed: 0n, duplicate: false, reason: "insufficient_credits" });
});

test("a batched result answering an amount it cannot carry is reported unavailable", async () => {
  const { client } = clientAnswering(
    '{"results":[{"ok":true,"consumed":1,"balance":"5"},{"ok":true,"consumed":1,"balance":"x"}]}',
  );

  const results = await client.consumeBatch([
    { key_id: "ak_live", amount: 1n, idempotency_key: "a" },
    { key_id: "ak_live", amount: 1n, idempotency_key: "b" },
  ]);

  assert.deepEqual(results.map((r) => [r.ok, r.balance, r.reason]), [
    [true, 5n, null],
    [false, null, "batch_unavailable"],
  ]);
});

test("the environment's amounts are read exactly", () => {
  const cfg = gateConfigFromEnv({
    APICREDITS_MIDDLEWARE_AMOUNT_PER_REQUEST: "10000000000000000",
    APICREDITS_MIDDLEWARE_LOW_BALANCE_THRESHOLD: "9007199254740993",
  });

  assert.equal(cfg.amountPerRequest, 10000000000000000n);
  assert.equal(cfg.lowBalanceThreshold, 9007199254740993n);
});

/** A client whose every call is answered `status` with `body`. */
function answering(status: number, body: unknown): TokensClient {
  const fetchFn = (async () =>
    new Response(JSON.stringify(body), {
      status,
      headers: { "content-type": "application/json" },
    })) as typeof fetch;
  return new TokensClient({ serviceUrl: "http://svc", fetchFn });
}

const REFUSALS: [string, Record<string, unknown>, bigint | null][] = [
  ["whole", { balance: 3 }, 3n],
  ["zero", { balance: 0 }, 0n],
  ["absent", {}, null],
  ["null", { balance: null }, null],
  ["text", { balance: "3" }, 3n],
  ["text beyond 2^53", { balance: "9007199254740993" }, 9007199254740993n],
  ["unreadable text", { balance: "x" }, null],
  ["fraction", { balance: 2.5 }, null],
  ["boolean", { balance: true }, null],
  ["negative", { balance: -1 }, null],
];

for (const [label, refusal, balance] of REFUSALS) {
  test(`a refusal carries its balance only when it states an amount (${label})`, async () => {
    const single = await answering(402, { error: "insufficient_credits", ...refusal }).consume(
      "ak_live",
      1n,
    );
    const [batched] = await answering(200, {
      results: [{ ok: false, reason: "insufficient_credits", ...refusal }],
    }).consumeBatch([{ key_id: "ak_live", amount: 1n, idempotency_key: "i-1" }]);

    assert.deepEqual([single.ok, single.reason, single.balance], [false, "insufficient_credits", balance]);
    assert.deepEqual([batched.ok, batched.reason, batched.balance], [false, "insufficient_credits", balance]);
  });
}

test("a refusal stating its balance with a zero fraction states none", async () => {
  // Written as source text: `JSON.stringify` cannot write `3.0`.
  const { client } = clientAnswering('{"error":"insufficient_credits","balance":3.0}', 402);

  assert.equal((await client.consume("ak_live", 1n, "idem-1")).balance, null);
});

test("an answer naming no reason states no balance", async () => {
  const single = await answering(500, { balance: 3 }).consume("ak_live", 1n);
  const [batched] = await answering(200, { results: [{ ok: false, balance: 3 }] }).consumeBatch([
    { key_id: "ak_live", amount: 1n, idempotency_key: "i-1" },
  ]);

  assert.deepEqual([single.reason, single.balance], ["insufficient_credits", null]);
  assert.deepEqual([batched.reason, batched.balance], ["insufficient_credits", null]);
});
