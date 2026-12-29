import assert from "node:assert/strict";
import test from "node:test";
import { matchRoute, resolveRedirectTarget } from "./router.js";

test("legacy routes redirect synchronously to canonical Studio/Dashboard routes", () => {
  const cases = [
    ["/dashboard", "/"],
    ["/dashboard/", "/"],
    ["/workspace", "/"],
    ["/workspace/", "/"],
    ["/workspace/query", "/studio/query"],
    ["/workspace/query/", "/studio/query"],
    ["/workspace/batch", "/"],
    ["/workspace/project", "/"],
    ["/workspace/query/abc123", "/studio/query/abc123"],
    ["/workspace/query/abc123/files", "/studio/query/abc123/files"],
    ["/workspace/query/abc123/check", "/studio/query/abc123/check"],
    ["/workspace/query/abc123/redo", "/studio/query/abc123/redo"],
    ["/workspace/query/abc123/redo/p456", "/studio/query/abc123/redo/p456"],
    ["/batches/b1", "/studio/batch/b1"],
    ["/projects/p1", "/studio/project/p1"],
    ["/studio", "/studio/chat"],
    ["/studio/s1", "/studio/chat/s1"],
    ["/studio/batch", "/"],
    ["/studio/batch/", "/"],
    ["/studio/project", "/"],
    ["/studio/project/", "/"],
  ];

  for (const [input, expected] of cases) {
    assert.equal(resolveRedirectTarget(input), expected, `Expected ${input} -> ${expected}`);
  }
});

test("canonical routes resolve directly without redirecting", () => {
  assert.deepEqual(matchRoute("/"), { name: "dashboard", params: {} });
  assert.deepEqual(matchRoute("/studio/query"), { name: "queryDraft", params: {} });
  assert.deepEqual(matchRoute("/studio/query/abc123"), {
    name: "querySource",
    params: { sessionId: "abc123" },
  });
  assert.deepEqual(matchRoute("/studio/query/abc123/files"), {
    name: "queryFiles",
    params: { sessionId: "abc123" },
  });
  assert.deepEqual(matchRoute("/studio/query/abc123/check"), {
    name: "queryCheck",
    params: { sessionId: "abc123" },
  });
  assert.deepEqual(matchRoute("/studio/query/abc123/redo"), {
    name: "queryRedo",
    params: { sessionId: "abc123" },
  });
  assert.deepEqual(matchRoute("/studio/query/abc123/redo/p456"), {
    name: "queryRecheck",
    params: { sessionId: "abc123", promptId: "p456" },
  });
  assert.deepEqual(matchRoute("/studio/batch/b1"), {
    name: "batchStudio",
    params: { batchId: "b1" },
  });
  assert.deepEqual(matchRoute("/studio/project/p1"), {
    name: "projectStudio",
    params: { projectId: "p1" },
  });
  assert.deepEqual(matchRoute("/studio/chat"), {
    name: "chatStudio",
    params: {},
  });
  assert.deepEqual(matchRoute("/studio/chat/s1"), {
    name: "chatStudio",
    params: { sessionId: "s1" },
  });
  assert.equal(resolveRedirectTarget("/studio/batch/b1"), null);
  assert.equal(resolveRedirectTarget("/studio/project/p1"), null);
  assert.equal(resolveRedirectTarget("/studio/chat/s1"), null);
});

test("unknown routes resolve to notfound", () => {
  assert.deepEqual(matchRoute("/no-such-page"), { name: "notfound", params: {} });
  assert.equal(resolveRedirectTarget("/no-such-page"), null);
});
