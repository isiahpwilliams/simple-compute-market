/** The TypeScript middleware reproduces the shared conformance session. */

import assert from "node:assert/strict";
import { test } from "node:test";

import { loadSession, runSession } from "./conformanceRunner.ts";

test("recorded session matches", async () => {
  await runSession(loadSession());
});

/** The session with the first step named `namePrefix` stating `balance`. */
function restated(namePrefix: string, balance: number | null) {
  const session = loadSession();
  const step = session.steps.find((s) => s.name.startsWith(namePrefix));
  assert.ok(step, `no step named ${namePrefix}`);
  step.expect.balance = balance;
  return session;
}

const DIFFERING: [string, string, number | null][] = [
  ["another number", "fourth request", 1],
  ["none where one is carried", "fourth request", null],
  ["one where none is carried", "an exhausted key short-circuits", 0],
];

for (const [label, namePrefix, balance] of DIFFERING) {
  test(`a body differing from the stated balance fails the step (${label})`, async () => {
    await assert.rejects(runSession(restated(namePrefix, balance)), /\] balance/);
  });
}
