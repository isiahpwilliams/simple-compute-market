/**
 * The client's reading and writing of amounts, through its injectable
 * `fetch`: a balance or consumed amount is read exactly from a JSON integer's
 * digits or decimal-digit text, any other number or text is refused rather
 * than rounded, and a charge is sent as a JSON integer within 2^53 - 1 and
 * as text beyond.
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

  assert.deepEqual(result, { ok: false, balance: 0n, consumed: 0n, duplicate: false, reason: "insufficient_credits" });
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
    [false, 0n, "batch_unavailable"],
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
