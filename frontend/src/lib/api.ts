import { publicEnv } from "./env";

export interface HealthResponse {
  status: "ok";
  app_name: string;
  version: string;
  environment: string;
  timestamp: string;
}

export interface ReadinessResponse {
  status: "ready" | "degraded";
  integrations: {
    supabase: boolean;
    groq: boolean;
    hindsight: boolean;
  };
  groq_model: string;
  hindsight_base_url: string;
  timestamp: string;
}

export async function fetchBackendHealth(): Promise<{
  health: HealthResponse | null;
  readiness: ReadinessResponse | null;
  error: string | null;
}> {
  try {
    const [healthRes, readyRes] = await Promise.all([
      fetch(`${publicEnv.apiBaseUrl}/health`, { cache: "no-store" }),
      fetch(`${publicEnv.apiBaseUrl}/health/ready`, { cache: "no-store" }),
    ]);

    if (!healthRes.ok || !readyRes.ok) {
      return {
        health: null,
        readiness: null,
        error: `Backend responded with status ${healthRes.status}/${readyRes.status}`,
      };
    }

    const [health, readiness] = (await Promise.all([
      healthRes.json(),
      readyRes.json(),
    ])) as [HealthResponse, ReadinessResponse];

    return { health, readiness, error: null };
  } catch (err) {
    return {
      health: null,
      readiness: null,
      error: err instanceof Error ? err.message : "Unable to reach backend API",
    };
  }
}
