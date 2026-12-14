import test from "node:test";
import assert from "node:assert/strict";
import { summarizeDocuments, documentError } from "./knowledgeStatus.js";

test("summarizeDocuments counts ready/processing/failed", () => {
  assert.deepEqual(
    summarizeDocuments([
      { status: "ready" },
      { status: "pending" },
      { status: "parsing" },
      { status: "failed" },
    ]),
    { total: 4, ready: 1, processing: 2, failed: 1 },
  );
});

test("summarizeDocuments handles empty list", () => {
  assert.deepEqual(summarizeDocuments(), { total: 0, ready: 0, processing: 0, failed: 0 });
});

test("documentError picks supported failure fields", () => {
  assert.equal(documentError({ error: "bad" }), "bad");
  assert.equal(documentError({ error_message: "parse failed" }), "parse failed");
  assert.equal(documentError({}), "");
});
