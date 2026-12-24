import assert from "node:assert/strict";
import { test } from "node:test";
import { fetchAllRowsForIds } from "./fetch-all.ts";
import { isMissingSession } from "./auth-session.ts";

function fakeTable(rowsPerId, serverCap) {
  return async (ids, from, to) => ({
    data: ids
      .flatMap((id) =>
        Array.from({ length: rowsPerId }, (_, index) => `${id}:${index}`)
      )
      .slice(from, Math.min(to + 1, from + serverCap)),
    error: null,
  });
}

for (const cap of [1000, 300]) {
  test(`all rows are read when the server caps responses at ${cap}`, async () => {
    const ids = Array.from({ length: 120 }, (_, index) => `inspection-${index}`);
    const { data, error } = await fetchAllRowsForIds(ids, fakeTable(248, cap));
    assert.equal(error, null);
    assert.equal(data.length, 120 * 248);
    assert.equal(new Set(data).size, data.length);
  });
}

test("a failed page returns the error and no partial data", async () => {
  let calls = 0;
  const result = await fetchAllRowsForIds(["a"], async () => {
    calls += 1;
    return calls === 1
      ? { data: ["row"], error: null }
      : { data: null, error: { message: "offline" } };
  });
  assert.deepEqual(result, { data: [], error: { message: "offline" } });
});

test("only a missing session counts as signed out", () => {
  assert.equal(isMissingSession({ name: "AuthSessionMissingError" }), true);
  assert.equal(isMissingSession({ name: "AuthRetryableFetchError" }), false);
  assert.equal(isMissingSession(null), false);
});
