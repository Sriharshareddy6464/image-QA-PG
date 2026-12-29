import test from "node:test";
import assert from "node:assert/strict";
import {
  labelPlacement,
  normalizedBox,
  overlayStyleFor,
  paintOrder,
  visibleDetections,
} from "./detectionGeometry.js";

test("maps normalized source coordinates directly to an overlay box", () => {
  assert.deepEqual(normalizedBox({ x_min: 0.1, y_min: 0.2, x_max: 0.4, y_max: 0.8 }), {
    left: 0.1, top: 0.2, width: 0.30000000000000004, height: 0.6000000000000001,
  });
});

test("accepts legacy normalized keys and clamps edge coordinates", () => {
  assert.deepEqual(normalizedBox({ x1: -0.2, y1: 0, x2: 1.2, y2: 1 }), {
    left: 0, top: 0, width: 1, height: 1,
  });
});

test("labels fit inside all four image corners for portrait, landscape and very wide frames", () => {
  for (const viewport of [{ width: 300, height: 600 }, { width: 600, height: 300 }, { width: 1200, height: 200 }]) {
    for (const [x1, y1, x2, y2] of [
      [0, 0, 0.12, 0.12], [0.88, 0, 1, 0.12], [0, 0.88, 0.12, 1], [0.88, 0.88, 1, 1],
    ]) {
      const placement = labelPlacement(normalizedBox([x1, y1, x2, y2]), viewport, { width: 156, height: 18 });
      assert.ok(placement.x >= 0 && placement.x + 156 <= viewport.width, JSON.stringify({ viewport, placement }));
      assert.ok(placement.y >= 0 && placement.y + 18 <= viewport.height, JSON.stringify({ viewport, placement }));
      if (x1 > 0.5) assert.equal(placement.anchor, "right");
      if (y1 === 0) assert.equal(placement.insideBox, true);
    }
  }
});

test("selected rejected detections remain visible when filtered boxes are hidden", () => {
  const accepted = [{ detection_id: "det_1" }];
  const filtered = [{ detection_id: "det_2", decision: "filtered" }];
  assert.deepEqual(visibleDetections(accepted, filtered, false, null), accepted);
  assert.deepEqual(visibleDetections(accepted, filtered, false, "det_2"), [...accepted, ...filtered]);
});

test("screen-space strokes and rejected dash lengths are visible", () => {
  assert.deepEqual(overlayStyleFor(false, false), { strokeWidth: 2, dashArray: undefined });
  assert.deepEqual(overlayStyleFor(true, true), { strokeWidth: 3, dashArray: "6 4" });
});

test("nested smaller boxes paint last and stay topmost for pointer selection", () => {
  const large = { detection_id: "large", bbox_normalized: [0.1, 0.1, 0.9, 0.9] };
  const small = { detection_id: "small", bbox_normalized: [0.4, 0.4, 0.6, 0.6] };
  assert.deepEqual(paintOrder([small, large]).map((item) => item.detection_id), ["large", "small"]);
});

test("rejects malformed geometry", () => {
  assert.equal(normalizedBox(null), null);
  assert.equal(normalizedBox([0, 1, 2]), null);
  assert.equal(normalizedBox([0, 0, "bad", 1]), null);
});
