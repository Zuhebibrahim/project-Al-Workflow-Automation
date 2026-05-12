import type { Metrics, WorkflowRun } from "./types";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export async function fetchWorkflows(): Promise<WorkflowRun[]> {
  const response = await fetch(`${API_BASE_URL}/workflows`);
  if (!response.ok) {
    throw new Error("Failed to fetch workflows");
  }
  return response.json();
}

export async function fetchMetrics(): Promise<Metrics> {
  const response = await fetch(`${API_BASE_URL}/metrics`);
  if (!response.ok) {
    throw new Error("Failed to fetch metrics");
  }
  return response.json();
}
