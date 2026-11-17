import { NextResponse } from "next/server";

export async function GET(): Promise<NextResponse> {
  const backendUrl = process.env.BACKEND_API_URL ?? "http://127.0.0.1:8000";
  const dashboardToken = process.env.DASHBOARD_READ_TOKEN;

  if (!dashboardToken) {
    return NextResponse.json(
      { detail: "DASHBOARD_READ_TOKEN is not configured." },
      { status: 500 },
    );
  }

  try {
    const response = await fetch(`${backendUrl}/api/dashboard/logs?limit=100`, {
      headers: { Authorization: `Bearer ${dashboardToken}` },
      cache: "no-store",
    });

    const payload = await response.json();
    return NextResponse.json(payload, { status: response.status });
  } catch {
    return NextResponse.json(
      { detail: "Backend logs are temporarily unavailable." },
      { status: 502 },
    );
  }
}
