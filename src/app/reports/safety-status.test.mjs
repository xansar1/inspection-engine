import assert from "node:assert/strict";
import { test } from "node:test";
import { getSafetyStatus } from "./safety-status.ts";

test("every stored safety clearance value maps to the right report label", () => {
  assert.equal(getSafetyStatus("cleared"), "Cleared");
  assert.equal(getSafetyStatus("blocked"), "Hold");
  assert.equal(getSafetyStatus("conditional"), "Hold");
  assert.equal(getSafetyStatus(null), "Not assessed");
  assert.equal(getSafetyStatus(undefined), "Not assessed");
});
