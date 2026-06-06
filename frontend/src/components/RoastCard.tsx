import type { RoastRecord } from '../types';

interface Props {
  roast: RoastRecord;
  featured?: boolean;
}

const VERDICT_EMOJIS: Record<string, string> = {
  done: '✅',
  failed: '❌',
  pending: '⏳',
};

function formatDate(iso: string) {
  return new Date(iso).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });
}

function truncate(str: string, n: number) {
  return str.length > n ? str.slice(0, n - 1) + '…' : str;
}

export default function RoastCard({ roast, featured = false }: Props) {
  const displayTitle = roast.title || roast.domain;

  return (
    <article className={`card${featured ? ' card--featured' : ''}`} id={`roast-${roast.id}`}>
      <header className="card__header">
        <div className="card__meta">
          <span className="card__domain">{roast.domain}</span>
          <span className="card__date">{formatDate(roast.created_at)}</span>
        </div>
        {roast.status === 'failed' && (
          <span className="card__badge card__badge--failed">Failed</span>
        )}
      </header>

      <h2 className="card__title" title={displayTitle}>
        {truncate(displayTitle, 80)}
      </h2>

      <a
        className="card__url"
        href={roast.url}
        target="_blank"
        rel="noopener noreferrer"
        title={roast.url}
      >
        {truncate(roast.url, 60)}
      </a>

      {roast.summary && (
        <section className="card__section">
          <h3 className="card__section-label">Summary</h3>
          <p className="card__text">{roast.summary}</p>
        </section>
      )}

      {roast.roast && (
        <section className="card__section card__section--roast">
          <h3 className="card__section-label">🔥 Roast</h3>
          <p className="card__text">{roast.roast}</p>
        </section>
      )}

      {roast.verdict && (
        <footer className="card__verdict">
          <span className="card__verdict-emoji">{VERDICT_EMOJIS[roast.status]}</span>
          <span className="card__verdict-text">"{roast.verdict}"</span>
        </footer>
      )}

      {roast.status === 'pending' && (
        <div className="card__pending">
          <span className="spinner spinner--small" />
          Generating roast…
        </div>
      )}
    </article>
  );
}
