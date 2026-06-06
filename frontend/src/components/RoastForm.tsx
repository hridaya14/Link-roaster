import { useState, useCallback, useRef } from 'react';
import { submitRoast } from '../api';
import type { RoastRecord } from '../types';

interface Props {
  onRoastCreated: (roast: RoastRecord) => void;
}

export default function RoastForm({ onRoastCreated }: Props) {
  const [url, setUrl] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const handleSubmit = useCallback(
    async (e: React.FormEvent) => {
      e.preventDefault();
      const trimmed = url.trim();
      if (!trimmed) return;

      setError(null);
      setLoading(true);

      try {
        const roast = await submitRoast(trimmed);
        setUrl('');
        onRoastCreated(roast);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Something went wrong.');
      } finally {
        setLoading(false);
        inputRef.current?.focus();
      }
    },
    [url, onRoastCreated]
  );

  return (
    <form className="roast-form" onSubmit={handleSubmit}>
      <div className="roast-form__inner">
        <span className="roast-form__icon">🔥</span>
        <input
          ref={inputRef}
          id="url-input"
          className="roast-form__input"
          type="url"
          placeholder="https://example.com"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          disabled={loading}
          autoFocus
          required
        />
        <button
          id="roast-submit-btn"
          className={`roast-form__btn${loading ? ' roast-form__btn--loading' : ''}`}
          type="submit"
          disabled={loading || !url.trim()}
        >
          {loading ? (
            <>
              <span className="spinner" />
              Roasting…
            </>
          ) : (
            'Roast it'
          )}
        </button>
      </div>
      {error && (
        <p className="roast-form__error" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}
