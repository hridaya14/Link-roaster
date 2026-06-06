import type { RoastRecord, RoastListResponse } from './types';

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000/api/v1';

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const msg = body?.detail ?? `HTTP ${res.status}`;
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export async function submitRoast(url: string): Promise<RoastRecord> {
  const res = await fetch(`${BASE_URL}/roasts/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url }),
  });
  return handleResponse<RoastRecord>(res);
}

export async function fetchRoasts(page = 1, pageSize = 12): Promise<RoastListResponse> {
  const res = await fetch(`${BASE_URL}/roasts/?page=${page}&page_size=${pageSize}`);
  return handleResponse<RoastListResponse>(res);
}

export async function fetchRoast(id: number): Promise<RoastRecord> {
  const res = await fetch(`${BASE_URL}/roasts/${id}`);
  return handleResponse<RoastRecord>(res);
}
