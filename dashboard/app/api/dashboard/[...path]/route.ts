import { NextRequest, NextResponse } from "next/server";

const BACKEND_URL = process.env.BACKEND_API_URL ?? "http://127.0.0.1:8000";

const ALLOWED_PATHS = new Set([
  "signals",
  "performance",
  "performance/trades",
  "performance/breakdown",
  "learning/loss-analysis",
  "learning/patterns",
  "learning/recommendations",
  "learning/backtest-scenarios",
  "logs",
  "optimization/tp-analytics",
  "optimization/strategy-benchmark",
  "optimization/score-calibration",
  "news/summary",
  "news/events",
  "news/restrictions",
  "news/correlations",
  "system/health",
]);

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  const token = process.env.DASHBOARD_READ_TOKEN;
  if (!token) {
    return NextResponse.json(
      { detail: "DASHBOARD_READ_TOKEN is not configured." },
      { status: 500 }
    );
  }

  const { path } = await context.params;
  const subPath = path.join("/");
  if (!ALLOWED_PATHS.has(subPath)) {
    return NextResponse.json({ detail: "Not found" }, { status: 404 });
  }

  const search = request.nextUrl.search;
  const targetUrl = `${BACKEND_URL}/api/dashboard/${subPath}${search}`;

  try {
    const response = await fetch(targetUrl, {
      method: "GET",
      headers: {
        Authorization: `Bearer ${token}`,
      },
      cache: "no-store",
      signal: AbortSignal.timeout(10000),
    });
    const text = await response.text();
    return new NextResponse(text, {
      status: response.status,
      headers: {
        "Content-Type": response.headers.get("content-type") ?? "application/json",
      },
    });
  } catch (err) {
    return NextResponse.json(
      { detail: err instanceof Error ? err.message : "Backend request failed" },
      { status: 502 }
    );
  }
}
