import { z } from "zod";
import { apiRequest } from "@/services/api-client";

/**
 * The weekly research watch: the topics pi checks in official sources, when it last ran and what
 * it found. Read-only. Backend: apps/api/app/modules/pi/research_watch_routes.py
 * (/api/v1/pi/research-watch), permission pi.settings.manage.
 */

export const watchFindingSchema = z.object({
  topic: z.string().catch(""),
  title: z.string(),
  url: z.string(),
  host: z.string().catch(""),
  found: z.string().catch(""),
});
export type WatchFinding = z.infer<typeof watchFindingSchema>;

export const researchWatchSchema = z.object({
  enabled: z.boolean().catch(false),
  topics: z.array(z.string()).catch([]),
  custom_topics: z.boolean().catch(false),
  last_run: z.string().nullable().catch(null),
  has_search_key: z.boolean().catch(false),
  findings: z.array(watchFindingSchema).catch([]),
});
export type ResearchWatch = z.infer<typeof researchWatchSchema>;

/** Only plain https addresses become links; anything else is shown as text. */
export function safeHref(url: string): string | null {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" ? parsed.href : null;
  } catch {
    return null;
  }
}

export const researchWatchService = {
  get: () =>
    apiRequest("GET", "/api/v1/pi/research-watch", researchWatchSchema),
};
