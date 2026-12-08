"use client";

import { Search } from "lucide-react";
import { Badge, Card, CardBody } from "@/components/ui/display";
import { EmptyState, ErrorState } from "@/components/app/states";
import { useScopedQuery } from "@/hooks/use-scoped";
import { researchWatchService, safeHref } from "../research-watch-service";

const KEY = ["pi", "research-watch"];

export function WatchTab() {
  const watch = useScopedQuery(KEY, () => researchWatchService.get());
  if (watch.isError)
    return (
      <ErrorState error={watch.error} onRetry={() => void watch.refetch()} />
    );
  if (watch.isPending)
    return <div className="h-40 animate-pulse rounded-xl bg-surface-sunken" />;
  const w = watch.data;
  return (
    <div className="space-y-4">
      <Card>
        <CardBody className="space-y-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge tone={w.enabled ? "success" : "neutral"}>
              {w.enabled ? "Research watch on" : "Research watch off"}
            </Badge>
            <Badge tone={w.has_search_key ? "success" : "warning"}>
              {w.has_search_key ? "Search key set" : "No search key"}
            </Badge>
          </div>
          <p className="text-[13px] text-muted-foreground">
            Once a week pi looks up these topics in official sources only and
            keeps what is new. Nothing is sent to customers.
            {w.last_run ? ` Last run ${w.last_run}.` : " It has not run yet."}
            {!w.enabled && " Turn it on in the workspace settings."}
            {w.enabled &&
              !w.has_search_key &&
              " Add a Tavily or Brave key under platform keys first."}
          </p>
          <div>
            <h2 className="mb-1 text-[13px] font-semibold">
              {w.custom_topics ? "Topics" : "Topics (starter list)"}
            </h2>
            <ul className="list-disc space-y-0.5 pl-5 text-[13px]">
              {w.topics.map((t) => (
                <li key={t}>{t}</li>
              ))}
            </ul>
          </div>
        </CardBody>
      </Card>
      <section className="space-y-2">
        <h2 className="text-[13px] font-semibold">What it found</h2>
        {w.findings.length === 0 ? (
          <EmptyState
            icon={Search}
            title="Nothing found yet"
            description="New items appear here after the first weekly run."
          />
        ) : (
          <ul className="space-y-2">
            {w.findings.map((f) => {
              const href = safeHref(f.url);
              return (
                <li key={f.url}>
                  <Card>
                    <CardBody className="space-y-0.5">
                      {href ? (
                        <a
                          href={href}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-[13px] font-medium underline"
                        >
                          {f.title}
                        </a>
                      ) : (
                        <span className="text-[13px] font-medium">
                          {f.title}
                        </span>
                      )}
                      <p className="text-[12px] text-muted-foreground">
                        {f.host} · {f.found} · {f.topic}
                      </p>
                    </CardBody>
                  </Card>
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </div>
  );
}
