// 백엔드 호출. 엔드포인트·본문 형식은 contracts/api/openapi.json 을 따른다.

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export async function ask(question, queryId) {
  const response = await fetch("/api/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(queryId ? { question, query_id: queryId } : { question }),
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = body.detail ?? {};
    throw new ApiError(response.status, detail.error_code ?? "http_error", detail.message ?? response.statusText);
  }
  return body; // 06 답변 스키마
}
