export async function api(path, { method = "GET", body } = {}) {
  let response;
  try {
    response = await fetch(path, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
    });
  } catch {
    throw new Error("서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.");
  }
  if (response.status === 204) return null;
  const result = await response.json().catch(() => null);
  if (!response.ok || result === null) {
    const detail = result?.detail;
    const message = typeof detail === "string" ? detail : Array.isArray(detail)
      ? detail.map((error) => error.msg.replace(/^Value error, /, "")).join(" ")
      : "요청을 처리하지 못했습니다.";
    const failure = new Error(message);
    failure.status = response.status;
    throw failure;
  }
  return result;
}
