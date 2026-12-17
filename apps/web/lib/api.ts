import type { components } from "./api-schema";

// Types generated from the FastAPI OpenAPI schema (npm run gen:api); never hand-written.
export type User = components["schemas"]["UserOut"];
export type Vehicle = components["schemas"]["VehicleOut"];
export type LiveState = components["schemas"]["LiveStateOut"];
export type PlanIn = components["schemas"]["PlanIn"];
export type PlanResponse = components["schemas"]["PlanResponse"];
export type Plan = components["schemas"]["PlanOut-Output"];
export type ObservationKind = components["schemas"]["ObservationKind"];
export type Trip = components["schemas"]["ActiveTripOut"];
export type TripStatus = components["schemas"]["ActiveTripStatusOut"];

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

/** Same-origin call to ev-api through the Next.js /api rewrite; the session cookie rides along. */
export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init,
    credentials: "same-origin",
    cache: "no-store",
    headers: { "Content-Type": "application/json", ...init.headers },
  });
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    // FastAPI validation errors carry a list in detail; show a generic message for those.
    const detail =
      typeof body?.detail === "string"
        ? body.detail
        : response.status === 422
          ? "Neplatné zadání."
          : response.statusText;
    throw new ApiError(response.status, detail);
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}
