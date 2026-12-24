// Every call to the backend goes through here.
export const API = process.env.NEXT_PUBLIC_API_URL ?? "https://twiggy-genie-3hh1.onrender.com";

export async function call(path: string, token: string | null, body?: unknown, method?: string) {
  const res = await fetch(API + path, {
    method: method ?? (body ? "POST" : "GET"),
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    const detail = Array.isArray(data.detail) ? data.detail[0]?.msg : data.detail;
    throw Object.assign(new Error(detail ?? data.message ?? `Request failed (${res.status})`), { status: res.status });
  }
  return res;
}

// The chat reply arrives as server-sent events: "data: {json}" followed by a blank line.
export async function readEvents(res: Response, onEvent: (e: any) => void) {
  const reader = res.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) return;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop()!; // the last piece may be incomplete
    for (const part of parts)
      if (part.startsWith("data: ")) onEvent(JSON.parse(part.slice(6)));
  }
}
