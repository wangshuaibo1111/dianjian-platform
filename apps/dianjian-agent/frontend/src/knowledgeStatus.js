export function summarizeDocuments(documents = []) {
  const summary = { total: documents.length, ready: 0, processing: 0, failed: 0 };
  for (const document of documents) {
    if (document.status === "ready") summary.ready += 1;
    else if (document.status === "failed") summary.failed += 1;
    else summary.processing += 1;
  }
  return summary;
}

export function documentError(document) {
  return document?.error || document?.error_message || document?.failure_reason || "";
}
