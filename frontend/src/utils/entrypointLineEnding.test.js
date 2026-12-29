import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const attributes = readFileSync(new URL("../../../.gitattributes", import.meta.url), "utf8");
const entrypoint = readFileSync(new URL("../../../backend/docker-entrypoint.sh", import.meta.url));

test("shell scripts have an LF checkout rule", () => {
  assert.match(attributes, /^\*\.sh text eol=lf$/m);
});

test("backend entrypoint uses LF line endings", () => {
  assert.equal(entrypoint.includes(Buffer.from([13, 10])), false);
});
