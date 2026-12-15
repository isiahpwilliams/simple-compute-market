/**
 * Batched-flush behavior and the framework adapters.
 *
 * The synchronous decision table is pinned by the conformance session;
 * these cover what is outside it: the optimistic batched charge path
 * (timing-dependent, so impl-local) and the two adapters end to end.
 * Mirrors the Python `test_gate.py`.
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  type ConsumeItem,
  type ConsumeResult,
  type TokensApi,
  type VerifyResult,
} from "../src/client.ts";
import { gateConfig, type GateConfig } from "../src/config.ts";
import { TokenGate } from "../src/gate.ts";
import { tokenGateMiddleware, withTokenGate } from "../src/adapter.ts";

class FakeClient implements TokensApi {
  verifyCalls = 0;
  consumeCalls: { keyId: string; amount: bigint }[] = [];
  batchCalls: ConsumeItem[][] = [];
  private balance: bigint;
  constructor(balance: bigint) {
    this.balance = balance;
  }

  async verify(_keyId: string, _secret: string): Promise<VerifyResult> {
    this.verifyCalls += 1;
    return { valid: true, status: "active", balance: this.balance };
  }
  async consume(keyId: string, amount: bigint): Promise<ConsumeResult> {
    this.consumeCalls.push({ keyId, amount });
    this.balance = this.balance > amount ? this.balance - amount : 0n;
    return { ok: true, balance: this.balance, consumed: amount, duplicate: false, reason: null };
  }
  async consumeBatch(items: ConsumeItem[]): Promise<ConsumeResult[]> {
    this.batchCalls.push([...items]);
    return items.map((item) => {
      this.balance = this.balance > item.amount ? this.balance - item.amount : 0n;
      return { ok: true, balance: this.balance, consumed: item.amount, duplicate: false, reason: null };
    });
  }
}

function cfg(partial: Partial<GateConfig> = {}): GateConfig {
  return gateConfig({
    serviceUrl: "http://svc",
    amountPerRequest: 1n,
    flushIntervalSeconds: 0,
    lowBalanceThreshold: 0n,
    purchase: { listingId: "lst-1" },
    ...partial,
  });
}

test("batched charges accumulate then flush once", async () => {
  const client = new FakeClient(10n);
  const gate = new TokenGate(cfg({ flushIntervalSeconds: 60, lowBalanceThreshold: 1n }), client);

  for (let i = 0; i < 3; i++) {
    const d = await gate.authorize("Bearer ak_live.s");
    assert.ok(d.allowed);
  }
  // Comfortably above threshold → no synchronous consume yet.
  assert.deepEqual(client.consumeCalls, []);
  assert.equal(client.verifyCalls, 1); // verify cached after the first

  await gate.flush();
  assert.equal(client.batchCalls.length, 1);
  assert.equal(client.batchCalls[0].length, 3);
});

test("charge goes synchronous near exhaustion", async () => {
  const client = new FakeClient(3n);
  // threshold 2: a charge that would leave <= 2 estimated is synchronous.
  const gate = new TokenGate(cfg({ flushIntervalSeconds: 60, lowBalanceThreshold: 2n }), client);

  const d = await gate.authorize("Bearer ak_live.s"); // 3 -> est 2 <= 2 => sync
  assert.ok(d.allowed);
  assert.equal(client.consumeCalls.length, 1);
  assert.deepEqual(client.batchCalls, []);
});

test("a balance beyond 2^53 is estimated exactly", async () => {
  // 2^53 + 1 less one charge is 2^53, above a threshold of 2^53 - 1, so the
  // charge is batched; through a float the balance would read 2^53 and the
  // charge would go synchronous.
  const client = new FakeClient(2n ** 53n + 1n);
  const gate = new TokenGate(cfg({ flushIntervalSeconds: 60, lowBalanceThreshold: 2n ** 53n - 1n }), client);

  assert.ok((await gate.authorize("Bearer ak_live.s")).allowed);

  assert.deepEqual(client.consumeCalls, []);
  await gate.flush();
  assert.deepEqual(client.batchCalls[0].map((item) => item.amount), [1n]);
});

test("a batched charge left unanswered is resent under its own idempotency key", async () => {
  // The first flush is applied but its answer cannot be read; the resend
  // carries the same key, so the service recognises it and debits once.
  class UnansweredOnceClient extends FakeClient {
    private answered = false;
    override async consumeBatch(items: ConsumeItem[]): Promise<ConsumeResult[]> {
      const results = await super.consumeBatch(items);
      if (this.answered) return results;
      this.answered = true;
      return items.map(() => ({ ok: false, balance: null, consumed: 0n, duplicate: false, reason: "batch_unavailable" }));
    }
  }
  const client = new UnansweredOnceClient(10n);
  const gate = new TokenGate(cfg({ flushIntervalSeconds: 60, lowBalanceThreshold: 1n }), client);

  assert.ok((await gate.authorize("Bearer ak_live.s")).allowed);
  await gate.flush();
  await gate.flush();

  const [first, resend] = client.batchCalls;
  assert.deepEqual(resend, first);
});

test("a batched charge the answer leaves out is requeued", async () => {
  class ShortAnswerOnceClient extends FakeClient {
    private answered = false;
    override async consumeBatch(items: ConsumeItem[]): Promise<ConsumeResult[]> {
      if (this.answered) return super.consumeBatch(items);
      this.answered = true;
      this.batchCalls.push([...items]);
      return [];
    }
  }
  const client = new ShortAnswerOnceClient(10n);
  const gate = new TokenGate(cfg({ flushIntervalSeconds: 60, lowBalanceThreshold: 1n }), client);

  assert.ok((await gate.authorize("Bearer ak_live.s")).allowed);
  await gate.flush();
  await gate.flush();

  const [first, resend] = client.batchCalls;
  assert.deepEqual(resend, first);
});

test("connect middleware allows valid and 402s exhausted", async () => {
  let balance = 1n;
  const client: TokensApi = {
    async verify() {
      return { valid: true, status: "active", balance };
    },
    async consume() {
      if (balance >= 1n) {
        balance -= 1n;
        return { ok: true, balance, consumed: 1n, duplicate: false, reason: null };
      }
      return { ok: false, balance: 0n, consumed: 0n, duplicate: false, reason: "insufficient_credits" };
    },
    async consumeBatch() {
      return [];
    },
  };
  const gate = new TokenGate(
    cfg({ purchase: { listingId: "lst-1", storefrontUrl: "http://sf" } }),
    client,
  );
  const mw = tokenGateMiddleware({ gate });

  // Drive the middleware with a fake req/res, capturing the deny write.
  const run = (
    path: string,
    authorization?: string,
  ): Promise<{ nexted: boolean; status: number; body: string }> =>
    new Promise((resolve) => {
      let status = 0;
      let body = "";
      const res = {
        statusCode: 200,
        setHeader() {},
        end(chunk?: string) {
          status = this.statusCode;
          body = chunk ?? "";
          resolve({ nexted: false, status, body });
        },
      };
      const req = {
        path,
        headers: authorization ? { authorization } : {},
      };
      mw(req, res as never, () => resolve({ nexted: true, status: 200, body: "" }));
    });

  const r1 = await run("/api/forecast", "Bearer ak_live.s");
  assert.ok(r1.nexted, "first request forwarded to the app");

  const r2 = await run("/api/forecast", "Bearer ak_live.s");
  assert.equal(r2.status, 402);
  const parsed = JSON.parse(r2.body);
  assert.equal(parsed.error, "insufficient_credits");
  assert.equal(parsed.purchase.listing_id, "lst-1");

  // Health is excluded — forwarded without a token.
  const r3 = await run("/health");
  assert.ok(r3.nexted);
});

/** A service holding two credits that refuses a three-credit charge with
 * `reason`, stating `balance` as its refusal states the key's. */
function refusingClient(
  balance: bigint | null,
  reason = "insufficient_credits",
): TokensApi & { consumeCalls: number } {
  return {
    consumeCalls: 0,
    async verify() {
      return { valid: true, status: "active", balance: 2n };
    },
    async consume() {
      this.consumeCalls += 1;
      return { ok: false, balance, consumed: 0n, duplicate: false, reason };
    },
    async consumeBatch() {
      return [];
    },
  };
}

test("the service's refusal of the charge states its balance", async () => {
  const gate = new TokenGate(cfg({ amountPerRequest: 3n }), refusingClient(2n));

  const decision = await gate.authorize("Bearer ak_live.s");

  assert.equal(decision.status, 402);
  assert.deepEqual(decision.body, {
    error: "insufficient_credits",
    balance: 2,
    purchase: { listing_id: "lst-1" },
  });
});

test("a refusal stating no balance is a 402 with none", async () => {
  const gate = new TokenGate(cfg({ amountPerRequest: 3n }), refusingClient(null));

  const decision = await gate.authorize("Bearer ak_live.s");

  assert.equal(decision.status, 402);
  assert.deepEqual(decision.body, { error: "insufficient_credits", purchase: { listing_id: "lst-1" } });
});

test("a refusal of a key known to be exhausted states no balance and asks no one", async () => {
  const client = refusingClient(2n);
  const gate = new TokenGate(cfg({ amountPerRequest: 3n }), client);
  assert.equal((await gate.authorize("Bearer ak_live.s")).body?.balance, 2);

  const decision = await gate.authorize("Bearer ak_live.s");

  assert.equal(decision.status, 402);
  assert.deepEqual(decision.body, { error: "insufficient_credits", purchase: { listing_id: "lst-1" } });
  assert.equal(client.consumeCalls, 1);
});

test("another refusal mapped to a 402 states no balance", async () => {
  const gate = new TokenGate(cfg({ amountPerRequest: 3n }), refusingClient(2n, "charge_mismatch"));

  const decision = await gate.authorize("Bearer ak_live.s");

  assert.equal(decision.status, 402);
  assert.deepEqual(decision.body, { error: "insufficient_credits", purchase: { listing_id: "lst-1" } });
});

test("a refusal beyond 2^53 states its balance as text", async () => {
  const gate = new TokenGate(cfg({ amountPerRequest: 3n }), refusingClient(2n ** 64n));

  const decision = await gate.authorize("Bearer ak_live.s");

  assert.equal(decision.status, 402);
  assert.equal(decision.body?.balance, "18446744073709551616");
});

test("fetch adapter returns 401 on a missing key", async () => {
  const client: TokensApi = {
    async verify() {
      return { valid: true, status: "active", balance: 5n };
    },
    async consume() {
      return { ok: true, balance: 4n, consumed: 1n, duplicate: false, reason: null };
    },
    async consumeBatch() {
      return [];
    },
  };
  const gate = new TokenGate(cfg(), client);
  const app = withTokenGate({ gate }, () => Response.json({ ok: true }));

  const denied = await app(new Request("http://app/api/forecast"));
  assert.equal(denied.status, 401);
  assert.equal(((await denied.json()) as { error: string }).error, "missing_api_key");

  const ok = await app(
    new Request("http://app/api/forecast", { headers: { authorization: "Bearer ak_live.s" } }),
  );
  assert.equal(ok.status, 200);
});

/** Fails rather than hangs when a gate never reaches the held verification. */
function within<T>(promise: Promise<T>, ms = 5000): Promise<T> {
  let timer: ReturnType<typeof setTimeout>;
  const timeout = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new Error(`not settled within ${ms} ms`)), ms);
  });
  return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
}

const CLOCKS: [string, (() => number) | undefined][] = [
  ["monotonic", undefined],
  ["frozen", () => 100],
];

/** Holds the first verification of one secret, answering it valid, until the test releases it. */
class HeldVerificationClient extends FakeClient {
  verified: string[] = [];
  private readonly held: string;
  private readonly accepted: string;
  private holding = false;
  private markStarted!: () => void;
  private releaseHeld!: () => void;
  readonly started = new Promise<void>((resolve) => (this.markStarted = resolve));
  private readonly released = new Promise<void>((resolve) => (this.releaseHeld = resolve));

  constructor(held: string, accepted: string) {
    super(10n);
    this.held = held;
    this.accepted = accepted;
  }

  release(): void {
    this.releaseHeld();
  }

  override async verify(_keyId: string, secret: string): Promise<VerifyResult> {
    this.verified.push(secret);
    if (secret === this.held && !this.holding) {
      this.holding = true;
      this.markStarted();
      await this.released;
      return { valid: true, status: "active", balance: 10n };
    }
    return secret === this.accepted
      ? { valid: true, status: "active", balance: 10n }
      : { valid: false, status: null, balance: 0n };
  }
}

for (const [clockName, clock] of CLOCKS) test(`a late answer for an older secret does not replace a newer one (${clockName} clock)`, async () => {
  const client = new HeldVerificationClient("ak_k.old", "ak_k.new");
  const gate = new TokenGate(cfg(), client, { clock });

  const old = gate.authorize("Bearer ak_k.old");
  await within(client.started);
  assert.ok((await gate.authorize("Bearer ak_k.new")).allowed);
  client.release();
  assert.ok((await within(old)).allowed);

  const again = await gate.authorize("Bearer ak_k.old");

  assert.equal(again.allowed, false);
  assert.equal(again.status, 401);
  assert.deepEqual(client.verified, ["ak_k.old", "ak_k.new", "ak_k.old"]);
});

for (const [clockName, clock] of CLOCKS) test(`a late answer does not outlast a newer refusal of the same secret (${clockName} clock)`, async () => {
  const client = new HeldVerificationClient("ak_k.old", "ak_k.new");
  const gate = new TokenGate(cfg(), client, { clock });

  assert.ok((await gate.authorize("Bearer ak_k.new")).allowed);
  const old = gate.authorize("Bearer ak_k.old");
  await within(client.started);
  assert.equal((await gate.authorize("Bearer ak_k.old")).allowed, false);
  client.release();
  await within(old);

  const again = await gate.authorize("Bearer ak_k.old");

  assert.equal(again.allowed, false);
  assert.equal(again.status, 401);
  assert.deepEqual(client.verified, ["ak_k.new", "ak_k.old", "ak_k.old", "ak_k.old"]);
});
