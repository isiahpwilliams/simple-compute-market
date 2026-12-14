/**
 * Client for the credits service's middleware-facing surface.
 *
 * Thin wrapper over `verify` / `consume` / `consume-batch`. All
 * verification and accounting authority lives in the service; this only
 * shapes requests and classifies responses into the small result vocab
 * the gate dispatches on. The `fetch` implementation is injectable so
 * the conformance harness can drive the real client against an
 * in-process server (mirroring Python's `httpx.MockTransport`).
 */

// Service reason vocabulary (mirrors services.keys_service constants).
export const KEY_NOT_FOUND = "key_not_found";
export const KEY_REVOKED = "key_revoked";
export const INSUFFICIENT_CREDITS = "insufficient_credits";

export interface VerifyResult {
  valid: boolean;
  status: string | null;
  balance: bigint;
}

/** A consumption's result, or its refusal; `balance` is `null` when a
 * refusal stated no amount or named no reason, or when there was no readable
 * answer. */
export interface ConsumeResult {
  ok: boolean;
  balance: bigint | null;
  consumed: bigint;
  duplicate: boolean;
  reason: string | null; // set when ok is false
}

export interface ConsumeItem {
  key_id: string;
  amount: bigint;
  idempotency_key: string;
}

export type FetchFn = typeof fetch;

function batchUnavailable(): ConsumeResult {
  return { ok: false, balance: null, consumed: 0n, duplicate: false, reason: "batch_unavailable" };
}

/**
 * The slice of the credits service the gate depends on. `TokensClient`
 * implements it over HTTP; tests provide a fake (mirroring the duck
 * typing the Python gate relies on).
 */
export interface TokensApi {
  verify(keyId: string, secret: string): Promise<VerifyResult>;
  consume(
    keyId: string,
    amount: bigint,
    idempotencyKey?: string,
  ): Promise<ConsumeResult>;
  consumeBatch(items: ConsumeItem[]): Promise<ConsumeResult[]>;
}

// The api family's rule for an amount -- a balance, a consumed amount, a
// charge: a JSON integer while it lies within 2^53 - 1, which every JSON
// reader holds exactly, and decimal-digit text beyond it. Either form is read
// into a `bigint`, never through `Number`: an answer is parsed with each JSON
// integer taken from its source digits (`integersExactly`), so one beyond
// 2^53 keeps every digit, and a number written with a fraction, a sign or an
// exponent is kept as its source text, which no amount matches. A runtime
// whose `JSON.parse` gives a reviver no source leaves every number parsed;
// a safe non-negative integer is then still exact, and any other refused.
const MAX_SAFE = BigInt(Number.MAX_SAFE_INTEGER);
const UINT256_MAX = (1n << 256n) - 1n;
const DIGITS = /^[0-9]{1,78}$/;

/** An answer's amount that is not one the family's rule writes. */
class UnreadableAmount extends Error {}

/** `value` as an exact amount; an absent one is zero, as the reference gate reads it. */
function readAmount(value: unknown): bigint {
  if (value === undefined || value === null) return 0n;
  let amount: bigint | null = null;
  if (typeof value === "string" && DIGITS.test(value)) amount = BigInt(value);
  if (typeof value === "bigint") amount = value;
  if (typeof value === "number" && Number.isSafeInteger(value) && value >= 0) amount = BigInt(value);
  if (amount === null || amount > UINT256_MAX) {
    throw new UnreadableAmount(`not an amount: ${JSON.stringify(value)}`);
  }
  return amount;
}

/** A JSON integer as a `bigint` read from its source digits, any other number as its source text. */
function integersExactly(_key: string, value: unknown, context?: { source?: string }): unknown {
  const source = context?.source;
  if (typeof value !== "number" || source === undefined) return value;
  return /^[0-9]+$/.test(source) ? BigInt(source) : source;
}

/** `value` as the service reads it: a JSON integer at magnitude within 2^53 - 1, text beyond. */
export function wireAmount(value: bigint): number | string {
  const magnitude = value < 0n ? -value : value;
  return magnitude <= MAX_SAFE ? Number(value) : value.toString();
}

/**
 * The balance a refusal states, or `null` where it states no amount. An
 * omitted or unreadable balance states nothing, so it is carried as absent
 * rather than read as `0`, which would state a balance the service never
 * gave; the refusal itself still stands, settled by its reason.
 */
function refusalBalance(value: unknown): bigint | null {
  if (value === undefined || value === null) return null;
  try {
    return readAmount(value);
  } catch (error) {
    if (error instanceof UnreadableAmount) return null;
    throw error;
  }
}

/**
 * A refusal read from an answer's object: one naming no reason fails closed
 * as `insufficient_credits` and states no balance, since the service refused
 * nothing it named.
 */
function refusal(named: string | undefined, balance: unknown): ConsumeResult {
  return {
    ok: false,
    balance: named === undefined ? null : refusalBalance(balance),
    consumed: 0n,
    duplicate: false,
    reason: named ?? INSUFFICIENT_CREDITS,
  };
}

/**
 * Calls the credits service for one gated app. Pass a custom `fetchFn`
 * to drive a pooled or mocked transport; defaults to the global
 * `fetch`.
 */
/**
 * A fresh idempotency key: the credits service requires one on every
 * consumption, and recognises a repeat of the consumption by it.
 */
export function randomIdempotencyKey(): string {
  // Hex, like Python's uuid4().hex — only needs to be unique per charge.
  return (
    Math.trunc(performance.now() * 1000).toString(16) +
    Math.trunc(Math.random() * 0xffffffff).toString(16)
  );
}

export class TokensClient implements TokensApi {
  private readonly base: string;
  private readonly headers: Record<string, string>;
  private readonly timeoutMs: number;
  private readonly fetchFn: FetchFn;

  constructor(opts: {
    serviceUrl: string;
    adminKey?: string;
    timeoutSeconds?: number;
    fetchFn?: FetchFn;
  }) {
    this.base = opts.serviceUrl.replace(/\/+$/, "");
    this.headers = {
      "content-type": "application/json",
      ...(opts.adminKey ? { "X-Admin-Key": opts.adminKey } : {}),
    };
    this.timeoutMs = (opts.timeoutSeconds ?? 10) * 1000;
    this.fetchFn = opts.fetchFn ?? fetch;
  }

  private async post(path: string, body: unknown): Promise<Response> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);
    try {
      return await this.fetchFn(this.base + path, {
        method: "POST",
        headers: this.headers,
        body: JSON.stringify(body),
        signal: controller.signal,
      });
    } finally {
      clearTimeout(timer);
    }
  }

  private static async json(resp: Response): Promise<Record<string, unknown>> {
    const text = await resp.text();
    if (!text) return {};
    try {
      return JSON.parse(text, integersExactly) as Record<string, unknown>;
    } catch {
      return {};
    }
  }

  async verify(keyId: string, secret: string): Promise<VerifyResult> {
    const resp = await this.post(`/api/v1/keys/${keyId}/verify`, { secret });
    if (resp.status !== 200) {
      // Auth/transport problems are treated as "not valid" — the gate
      // denies rather than failing open.
      return { valid: false, status: null, balance: 0n };
    }
    const data = await TokensClient.json(resp);
    try {
      return {
        valid: Boolean(data.valid),
        status: (data.status as string | null) ?? null,
        balance: readAmount(data.balance),
      };
    } catch (error) {
      // An answer whose balance cannot be carried exactly says nothing
      // reliable about the key, so the gate denies.
      if (error instanceof UnreadableAmount) return { valid: false, status: null, balance: 0n };
      throw error;
    }
  }

  async consume(
    keyId: string,
    amount: bigint,
    idempotencyKey?: string,
  ): Promise<ConsumeResult> {
    const body: Record<string, unknown> = {
      amount: wireAmount(amount),
      idempotency_key: idempotencyKey ?? randomIdempotencyKey(),
    };
    const resp = await this.post(`/api/v1/keys/${keyId}/consume`, body);
    const data = await TokensClient.json(resp);
    if (!(resp.status === 200 && data.ok)) {
      // Refusals carry {error: reason, balance: B}; an unexpected status
      // with no error maps to insufficient_credits so the gate fails closed.
      return refusal((data.error as string) ?? (data.reason as string), data.balance);
    }
    try {
      return {
        ok: true,
        balance: readAmount(data.balance),
        consumed: readAmount(data.consumed),
        duplicate: Boolean(data.duplicate),
        reason: null,
      };
    } catch (error) {
      if (!(error instanceof UnreadableAmount)) throw error;
      // An answer whose amounts cannot be read is no answer: the gate
      // fails closed on it as on any answer it cannot read, stating no
      // balance.
      return { ok: false, balance: null, consumed: 0n, duplicate: false, reason: INSUFFICIENT_CREDITS };
    }
  }

  async consumeBatch(items: ConsumeItem[]): Promise<ConsumeResult[]> {
    const resp = await this.post("/api/v1/keys/consume-batch", {
      items: items.map((item) => ({ ...item, amount: wireAmount(item.amount) })),
    });
    if (resp.status !== 200) {
      // The whole flush failed at the transport/auth layer; report every
      // item as a soft failure so the caller can retry.
      return items.map(batchUnavailable);
    }
    const data = await TokensClient.json(resp);
    const results = (data.results as Record<string, unknown>[]) ?? [];
    return results.map((r) => {
      if (!r.ok) return refusal((r.reason as string) ?? (r.error as string), r.balance);
      try {
        return {
          ok: true,
          balance: readAmount(r.balance),
          consumed: readAmount(r.consumed),
          duplicate: Boolean(r.duplicate),
          reason: null,
        };
      } catch (error) {
        // An item whose amounts cannot be read is reported unavailable, as
        // an item of a flush the service did not answer is.
        if (error instanceof UnreadableAmount) return batchUnavailable();
        throw error;
      }
    });
  }
}
