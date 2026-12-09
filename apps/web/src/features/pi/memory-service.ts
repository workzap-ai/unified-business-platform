import { z } from "zod";
import { apiRequest } from "@/services/api-client";

/**
 * What pi remembers about customers, for staff: search, the version trail of one memory, a
 * correction (the old wording is kept as an earlier version) and removal (every version goes).
 * Backend: apps/api/app/modules/pi/memory_routes.py (search and history, permission
 * pi.memory.read) and the existing PATCH and DELETE /pi/memory/{id} (also need pi.inbox.reply).
 */

export const memorySchema = z.object({
  id: z.string(),
  customer_id: z.string(),
  customer_name: z.string().nullable().catch(null),
  kind: z.string().catch("context"),
  content: z.string(),
  status: z.string().catch("active"),
  version: z.number().catch(1),
  replaces_id: z.string().nullable().catch(null),
  created_at: z.string().catch(""),
});
export type Memory = z.infer<typeof memorySchema>;

const searchSchema = z.object({
  query: z.string().catch(""),
  limit: z.number().catch(50),
  items: z.array(memorySchema).catch([]),
});
const historySchema = z.object({
  id: z.string(),
  versions: z.array(memorySchema).catch([]),
});
const correctedSchema = z.object({
  id: z.string(),
  content: z.string(),
  version: z.number().catch(1),
});

export const MIN_QUERY = 2;

export const memoryService = {
  search: (q: string, includeHistory: boolean) =>
    apiRequest("GET", "/pi/memory/search", searchSchema, {
      query: { q: q.trim(), include_history: includeHistory },
    }),
  history: (id: string) =>
    apiRequest("GET", `/pi/memory/${id}/history`, historySchema),
  correct: (id: string, content: string) =>
    apiRequest("PATCH", `/pi/memory/${id}`, correctedSchema, {
      body: { content },
    }),
  remove: async (id: string) => {
    await apiRequest("DELETE", `/pi/memory/${id}`, null);
  },
};
