import { NextResponse } from "next/server";
import logger from "@/lib/logger";

const BACKEND = process.env.BACKEND_URL ?? "http://localhost:8000";

export async function GET() {
  const start = Date.now();

  try {
    const res = await fetch(`${BACKEND}/eval/metrics`, {
      next: { revalidate: 0 },
    });

    if (!res.ok) {
      logger.warn({ status: res.status }, "FastAPI /eval/metrics returned non-200");
      return NextResponse.json(
        { error: `Backend returned ${res.status}` },
        { status: 502 }
      );
    }

    const data = await res.json();
    const latencyMs = Date.now() - start;

    logger.info(
      {
        latencyMs,
        available: data.available,
        evalScore: data.eval?.overall_score,
        redTeamPass: data.red_team?.pass,
      },
      "metrics fetched"
    );

    return NextResponse.json(data);
  } catch (err) {
    const latencyMs = Date.now() - start;
    logger.error({ err, latencyMs }, "failed to fetch eval metrics");
    return NextResponse.json(
      { error: "Could not reach the backend. Is FastAPI running on port 8000?" },
      { status: 503 }
    );
  }
}
