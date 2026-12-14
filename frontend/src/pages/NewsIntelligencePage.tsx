import { useState } from "react";
import { ExternalLink, Newspaper } from "lucide-react";
import { aurumApi } from "../api/client";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { FreshnessBadge } from "../components/ui/FreshnessBadge";
import { LoadingSkeleton } from "../components/ui/LoadingSkeleton";
import { PageHeader } from "../components/ui/PageHeader";
import { StatusBadge } from "../components/ui/StatusBadge";
import { useApiQuery } from "../hooks/useApiQuery";

export function NewsIntelligencePage() {
  const [metal, setMetal] = useState<"" | "GOLD" | "SILVER">("");
  const [verification, setVerification] = useState("");

  const news = useApiQuery(
    (signal) =>
      aurumApi.getNewsIntelligence(
        {
          metal: metal || undefined,
          verification_status: verification || undefined,
          limit: 30,
        },
        signal
      ),
    [metal, verification]
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="News Intelligence & FinBERT Sentiment"
        subtitle="Source-verified financial news, corroboration counts, and sentiment scoring."
        lastUpdated={news.lastFetchedAt}
        onRefresh={news.refetch}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={metal}
              onChange={(e) => setMetal(e.target.value as "" | "GOLD" | "SILVER")}
              className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
            >
              <option value="">All Metals</option>
              <option value="GOLD">Gold</option>
              <option value="SILVER">Silver</option>
            </select>
            <select
              value={verification}
              onChange={(e) => setVerification(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
            >
              <option value="">All Provenance</option>
              <option value="VERIFIED">VERIFIED</option>
              <option value="CORROBORATED">CORROBORATED</option>
              <option value="UNVERIFIED">UNVERIFIED</option>
            </select>
          </div>
        }
      />

      {news.error && <ErrorState message={news.error} onRetry={news.refetch} />}

      {news.loading ? (
        <LoadingSkeleton variant="cards" count={4} />
      ) : (news.data?.articles.length ?? 0) === 0 ? (
        <EmptyState
          icon={Newspaper}
          status={news.data?.status ?? "not_connected"}
          title="No verified news articles stored yet"
          description={
            news.data?.message ??
            "Configure NEWS_API_KEY or RSS feeds in the backend to populate verified news."
          }
          hint="Only real ingested articles are shown — no placeholder or fabricated headlines."
        />
      ) : (
        <div className="space-y-4">
          {news.data!.articles.map((art) => {
            const score = art.sentiment_score !== null ? Number(art.sentiment_score) : null;
            return (
              <article
                key={art.id}
                className="rounded-xl border border-slate-800 bg-slate-900/80 p-4 transition hover:border-slate-700"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
                      <span className="font-mono font-semibold text-gold-400">
                        {art.source_name}
                      </span>
                      <span>•</span>
                      <FreshnessBadge timestamp={art.published_at} />
                      <span>•</span>
                      <span>{art.corroboration_count} source(s)</span>
                    </div>
                    <h3 className="text-sm font-semibold text-white">
                      <a
                        href={art.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1.5 hover:text-gold-400"
                      >
                        {art.title}
                        <ExternalLink className="h-3.5 w-3.5 shrink-0 text-slate-500" />
                      </a>
                    </h3>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={art.verification_status} />
                    {art.finbert_label && (
                      <StatusBadge
                        status={art.finbert_label}
                        label={`${art.finbert_label}${score !== null ? ` (${score.toFixed(2)})` : ""}`}
                      />
                    )}
                  </div>
                </div>
                {art.raw_summary && (
                  <p className="mt-2 line-clamp-2 text-xs text-slate-400">{art.raw_summary}</p>
                )}
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                  <div className="flex flex-wrap gap-1.5">
                    {art.linked_symbols.map((sym) => (
                      <span
                        key={sym}
                        className="rounded bg-slate-800 px-2 py-0.5 font-mono text-slate-300"
                      >
                        {sym}
                      </span>
                    ))}
                    {art.macro_tags.map((tag) => (
                      <span
                        key={tag}
                        className="rounded border border-slate-700 px-2 py-0.5 font-mono text-slate-400"
                      >
                        #{tag}
                      </span>
                    ))}
                  </div>
                  {art.sentiment_model_version && (
                    <span className="font-mono">Model: {art.sentiment_model_version}</span>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
