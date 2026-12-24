import test from "node:test";
import assert from "node:assert/strict";
import { labelPosition, normalizedBox } from "./detectionGeometry.js";

test("maps normalized source coordinates directly to an overlay box", () => {
  assert.deepEqual(normalizedBox({ x_min: 0.1, y_min: 0.2, x_max: 0.4, y_max: 0.8 }), {
    left: 0.1, top: 0.2, width: 0.30000000000000004, height: 0.6000000000000001,
  });
});

test("accepts legacy normalized keys and clamps edge coordinates", () => {
  assert.deepEqual(normalizedBox({ x1: -0.2, y1: 0, x2: 1.2, y2: 1 }), {
    left: 0, top: 0, width: 1, height: 1,
  });
  assert.deepEqual(labelPosition(normalizedBox([0, 0, 0.2, 0.3])), { left: "2%", top: "4%" });
});

test("rejects malformed geometry", () => {
  assert.equal(normalizedBox(null), null);
  assert.equal(normalizedBox([0, 1, 2]), null);
  assert.equal(normalizedBox([0, 0, "bad", 1]), null);
});
