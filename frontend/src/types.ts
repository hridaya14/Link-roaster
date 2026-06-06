export type RoastStatus = 'pending' | 'done' | 'failed';

export interface RoastRecord {
  id: number;
  url: string;
  domain: string;
  title: string;
  summary: string | null;
  roast: string | null;
  verdict: string | null;
  status: RoastStatus;
  created_at: string;
}

export interface RoastListResponse {
  items: RoastRecord[];
  total: number;
  page: number;
  page_size: number;
}

export interface ApiError {
  detail?: string;
  message?: string;
}
