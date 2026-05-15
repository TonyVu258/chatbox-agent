import { NextRequest } from "next/server";

const PY_AI_BASE_URL = (process.env.PY_AI_BASE_URL || "http://python-ai:8000").replace(/\/+$/, "");

export async function POST(req: NextRequest) {
  // This route is an SSE proxy. All tools + tool-loop live in Python.
  let body: unknown;
  try {
    body = await req.json();
  } catch {
    return new Response(JSON.stringify({ error: "Invalid JSON body" }), {
      status: 400,
      headers: { "Content-Type": "application/json; charset=utf-8" },
    });
  }

  const upstream = await fetch(`${PY_AI_BASE_URL}/agent/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body ?? {}),
  });

  if (!upstream.ok || !upstream.body) {
    const errText = await upstream.text().catch(() => "");
    return new Response(
      JSON.stringify({ error: "Upstream python-ai error", status: upstream.status, detail: errText }),
      { status: 502, headers: { "Content-Type": "application/json; charset=utf-8" } }
    );
  }

  // Pass-through streaming body; force SSE headers for browsers/proxies.
  const headers = new Headers();
  headers.set("Content-Type", "text/event-stream; charset=utf-8");
  headers.set("Cache-Control", "no-cache, no-transform");
  headers.set("Connection", "keep-alive");

  return new Response(upstream.body, { status: 200, headers });
}
 