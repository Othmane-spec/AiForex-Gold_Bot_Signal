import { NextRequest, NextResponse } from "next/server";

const ALLOWED_PATHS = new Set([
  "settings",
  "test",
  "reports/preview",
  "history",
]);

async function proxyRequest(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
): Promise<NextResponse> {
  const backendUrl = process.env.BACKEND_API_URL ?? "http://127.0.0.1:8000";
  const dashboardToken = process.env.DASHBOARD_READ_TOKEN;

  if (!dashboardToken) {
    return NextResponse.json(
      { detail: "DASHBOARD_READ_TOKEN is not configured." },
      { status: 500 },
    );
  }

  const { path } = await context.params;
  const subPath = path.join("/");
  if (!ALLOWED_PATHS.has(subPath)) {
    return NextResponse.json({ detail: "Not found" }, { status: 404 });
  }

  const isWrite = request.method === "PUT" || request.method === "POST";
  const authorization = isWrite
    ? request.headers.get("Authorization")
    : `Bearer ${dashboardToken}`;
  if (!authorization?.startsWith("Bearer ") ||
      (isWrite && authorization === `Bearer ${dashboardToken}`)) {
    return NextResponse.json({ detail: "Dashboard administrator required." }, { status: 403 });
  }

  const search = request.nextUrl.search || "";
  const targetUrl = `${backendUrl}/api/dashboard/notifications/${subPath}${search}`;

  try {
    const init: RequestInit = {
      method: request.method,
      headers: {
        Authorization: authorization,
        "Content-Type": "application/json",
      },
      cache: "no-store",
    };
    if (request.method !== "GET" && request.method !== "HEAD") {
      const bodyText = await request.text();
      if (bodyText) {
        init.body = bodyText;
      }
    }
    const response = await fetch(targetUrl, init);
    const payload = await response.json();
    return NextResponse.json(payload, { status: response.status });
  } catch {
    return NextResponse.json(
      { detail: "Backend notification service is temporarily unavailable." },
      { status: 502 },
    );
  }
}

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
): Promise<NextResponse> {
  return proxyRequest(request, context);
}

export async function PUT(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
): Promise<NextResponse> {
  return proxyRequest(request, context);
}

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
): Promise<NextResponse> {
  return proxyRequest(request, context);
}
