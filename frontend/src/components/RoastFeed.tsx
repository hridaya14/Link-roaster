import { useState, useEffect, useCallback } from 'react';
import RoastCard from './RoastCard';
import { fetchRoasts } from '../api';
import type { RoastRecord } from '../types';

interface Props {
  newRoast: RoastRecord | null;
}

const PAGE_SIZE = 12;

export default function RoastFeed({ newRoast }: Props) {
  const [roasts, setRoasts] = useState<RoastRecord[]>([]);
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (p: number) => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchRoasts(p, PAGE_SIZE);
      setRoasts(data.items);
      setTotal(data.total);
      setPage(p);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load roasts.');
    } finally {
      setLoading(false);
    }
  }, []);

  // Initial load
  useEffect(() => {
    load(1);
  }, [load]);

  // Prepend fresh roast to the top when one is submitted
  useEffect(() => {
    if (!newRoast) return;
    setRoasts((prev) => {
      // Avoid duplicate if it reloads from API too
      if (prev.some((r) => r.id === newRoast.id)) return prev;
      return [newRoast, ...prev];
    });
    setTotal((t) => t + 1);
  }, [newRoast]);

  const totalPages = Math.ceil(total / PAGE_SIZE);

  if (loading && roasts.length === 0) {
    return (
      <div className="feed__loading">
        <span className="spinner" />
        <span>Loading roasts…</span>
      </div>
    );
  }

  if (error) {
    return (
      <div className="feed__error" role="alert">
        <p>{error}</p>
        <button className="btn-ghost" onClick={() => load(page)}>
          Retry
        </button>
      </div>
    );
  }

  if (roasts.length === 0) {
    return (
      <div className="feed__empty">
        <span>🌵</span>
        <p>No roasts yet. Be the first to submit a URL!</p>
      </div>
    );
  }

  return (
    <section className="feed">
      <div className="feed__grid">
        {roasts.map((roast, i) => (
          <RoastCard key={roast.id} roast={roast} featured={i === 0 && page === 1} />
        ))}
      </div>

      {totalPages > 1 && (
        <nav className="pagination" aria-label="Roast history pages">
          <button
            className="pagination__btn"
            onClick={() => load(page - 1)}
            disabled={page <= 1 || loading}
          >
            ← Prev
          </button>
          <span className="pagination__info">
            Page {page} of {totalPages}
          </span>
          <button
            className="pagination__btn"
            onClick={() => load(page + 1)}
            disabled={page >= totalPages || loading}
          >
            Next →
          </button>
        </nav>
      )}
    </section>
  );
}
