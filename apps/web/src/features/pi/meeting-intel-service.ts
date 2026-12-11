import { z } from "zod";
import { ApiError, API_BASE, apiRequest } from "@/services/api-client";

/**
 * Meeting intelligence: a meeting's transcript, what pi understood from it, and the review that
 * decides what reaches the customer's memory. Live data only (no sample data).
 * Backend: apps/api/app/modules/pi_meetings/routes.py (/api/v1/pi/meeting-intel).
 */

export const INSIGHT_KINDS = [
  "summary",
  "problem",
  "requirement_explicit",
  "requirement_implicit",
  "root_cause",
  "impact",
  "decision",
  "commitment",
  "action",
  "question",
  "risk",
  "next_step",
] as const;
export type InsightKind = (typeof INSIGHT_KINDS)[number];

export const INSIGHT_LABELS: Record<InsightKind, string> = {
  summary: "Summary",
  problem: "Problem",
  requirement_explicit: "Asked for",
  requirement_implicit: "Likely need",
  root_cause: "Root cause",
  impact: "Impact",
  decision: "Decision",
  commitment: "Commitment",
  action: "Action",
  question: "Open question",
  risk: "Risk",
  next_step: "Next step",
};

export const BASES = [
  "stated",
  "inferred",
  "estimate",
  "recommendation",
] as const;
export type Basis = (typeof BASES)[number];

/** Why an insight is trusted: "stated" is what a person said; the rest is pi's own conclusion. */
export const BASIS_LABELS: Record<Basis, string> = {
  stated: "Said in the meeting",
  inferred: "pi's conclusion",
  estimate: "pi's estimate",
  recommendation: "pi's suggestion",
};

export const MEETING_STATUS_LABELS: Record<string, string> = {
  created: "Waiting for a transcript",
  uploaded: "Uploaded",
  transcribing: "Transcribing",
  analysing: "Ready to analyse",
  review: "Ready to review",
  approved: "Reviewed",
  failed: "Needs a retry",
};

export const PI_MODES = ["off", "listen", "speak"] as const;
export type PiMode = (typeof PI_MODES)[number];

export const meetingSchema = z.object({
  id: z.string(),
  title: z.string().catch(""),
  customer_id: z.string().nullable().catch(null),
  source: z.string().catch("upload"),
  status: z.string().catch("created"),
  pi_mode: z.enum(PI_MODES).catch("off"),
  language: z.string().catch(""),
  consent_at: z.string().nullable().catch(null),
  has_recording: z.boolean().catch(false),
  duration_ms: z.number().catch(0),
  held_at: z.string().nullable().catch(null),
  retention_until: z.string().nullable().catch(null),
  failure_reason: z.string().catch(""),
  created_at: z.string().nullable().catch(null),
  // the meeting's agent (how pi listens); null means "pi"
  agent_key: z.string().nullable().catch(null),
});
export type Meeting = z.infer<typeof meetingSchema>;

export const chapterSchema = z.object({
  start_line: z.number(),
  start_ms: z.number().catch(0),
  end_ms: z.number().catch(0),
  title: z.string().catch(""),
  summary: z.string().catch(""),
});
export const momentSchema = z.object({
  kind: z.string().catch(""),
  text: z.string().catch(""),
  line: z.number(),
  start_ms: z.number().catch(0),
});
export const chaptersSchema = z.object({
  made_at: z.string().nullable().catch(null),
  chapters: z.array(chapterSchema).catch([]),
  moments: z.array(momentSchema).catch([]),
  lines: z.number().catch(0),
});
export type Chapters = z.infer<typeof chaptersSchema>;

export const insightSchema = z.object({
  id: z.string(),
  kind: z.enum(INSIGHT_KINDS).catch("summary"),
  basis: z.enum(BASES).catch("inferred"),
  text: z.string(),
  confidence: z.number().catch(0),
  segment_refs: z.array(z.number()).catch([]),
  owner_label: z.string().catch(""),
  due_text: z.string().catch(""),
  review_status: z
    .enum(["pending", "approved", "rejected", "edited"])
    .catch("pending"),
  written_to_brain: z.boolean().catch(false),
  brain_ref: z.string().catch(""),
});
export type Insight = z.infer<typeof insightSchema>;

export const segmentSchema = z.object({
  ordinal: z.number(),
  start_ms: z.number().catch(0),
  end_ms: z.number().catch(0),
  speaker: z.string().catch(""),
  text: z.string(),
});
export type Segment = z.infer<typeof segmentSchema>;

export const SPEAKER_ROLES = ["customer", "staff", "other", "unknown"] as const;
export type SpeakerRole = (typeof SPEAKER_ROLES)[number];

const speakerSchema = z.object({
  id: z.string(),
  label: z.string(),
  role: z.enum(SPEAKER_ROLES).catch("unknown"),
});
export type Speaker = z.infer<typeof speakerSchema>;

const detailSchema = meetingSchema.extend({
  participants: z.array(z.string()).catch([]),
  // who each speaker is, as confirmed by a person; "unknown" until then
  speakers: z.array(speakerSchema).catch([]),
  // every line of the transcript; `segments` is one page of it
  segments_total: z.number().catch(0),
  segments: z.array(segmentSchema).catch([]),
  insights: z.array(insightSchema).catch([]),
});
export type MeetingDetail = z.infer<typeof detailSchema>;

const hitSchema = z.object({
  meeting_id: z.string(),
  title: z.string().catch(""),
  ordinal: z.number().catch(0),
  start_ms: z.number().catch(0),
  text: z.string(),
});
export type SearchHit = z.infer<typeof hitSchema>;

const approvedSchema = insightSchema.extend({
  wrote: z.string().catch(""),
  note: z.string().catch(""),
});
export type Approved = z.infer<typeof approvedSchema>;

export type NewMeeting = {
  title: string;
  consent_given: boolean;
  consent_note?: string;
  customer_id?: string | null;
};

/** pi's bot in a Zoom, Meet or Teams call (the provider runs it; see docs/pi-saas/pi-meeting-bot.md). */
export const BOT_STEPS = [
  "requested",
  "joining",
  "waiting",
  "recording",
  "done",
] as const;
export const BOT_STATUS_LABELS: Record<string, string> = {
  requested: "Sending pi to the call",
  joining: "pi is joining",
  waiting: "Waiting for the host to let pi in",
  in_call: "pi is in the call",
  recording: "pi is listening and taking notes",
  denied: "The host did not allow recording",
  ended: "pi has left the call",
  done: "The call is finished",
  failed: "pi could not join",
};
export const botSchema = z.object({
  id: z.string(),
  status: z.string().catch("requested"),
  active: z.boolean().catch(false),
  sub_code: z.string().catch(""),
  host: z.string().catch(""),
  bot_name: z.string().catch(""),
  started_at: z.string().nullable().catch(null),
  ended_at: z.string().nullable().catch(null),
});
export type Bot = z.infer<typeof botSchema>;
export const CALL_SOURCES = ["zoom", "meet", "teams"] as const;

export const DOCUMENT_KINDS = ["summary_pdf", "deck_pptx"] as const;
export type DocumentKind = (typeof DOCUMENT_KINDS)[number];
export const DOCUMENT_LABELS: Record<DocumentKind, string> = {
  summary_pdf: "Summary PDF",
  deck_pptx: "Deck (PowerPoint)",
};
export const documentSchema = z.object({
  id: z.string(),
  kind: z.enum(DOCUMENT_KINDS).catch("summary_pdf"),
  status: z.string().catch("draft"),
  title: z.string().catch(""),
  language: z.string().catch("en"),
  size_bytes: z.number().catch(0),
  insights_used: z.number().catch(0),
  lines_left_out: z.number().catch(0),
  approved_at: z.string().nullable().catch(null),
  created_at: z.string().nullable().catch(null),
});
export type MeetingDocument = z.infer<typeof documentSchema>;

const BASE = "/pi/meeting-intel";

const planLineSchema = z.object({
  kind: z.string(),
  text: z.string(),
  refs: z.array(z.number()).catch([]),
  tool: z.string().catch(""),
  owner: z.string().catch(""),
  due: z.string().catch(""),
  note: z.string().catch(""),
});
export type PlanLine = z.infer<typeof planLineSchema>;
export const actionPlanSchema = z.object({
  lines: z.array(planLineSchema).catch([]),
  suggestions: z.array(planLineSchema).catch([]),
  recap_draft: z.string().catch(""),
});
export type ActionPlan = z.infer<typeof actionPlanSchema>;

export const meetingIntelService = {
  // Send pi to a call. The person confirms everyone in the call will be told pi is an AI notetaker.
  sendBot: (input: {
    meeting_url: string;
    title: string;
    customer_id?: string | null;
    consent: boolean;
  }) =>
    apiRequest(
      "POST",
      `${BASE}/bot`,
      z.object({ meeting: meetingSchema, bot: botSchema }),
      { body: input },
    ),
  bot: (id: string) =>
    apiRequest(
      "GET",
      `${BASE}/${id}/bot`,
      z.object({
        bot: botSchema.nullable().catch(null),
        meeting_status: z.string().catch(""),
      }),
    ),
  leaveBot: (id: string) =>
    apiRequest("POST", `${BASE}/${id}/bot/leave`, z.object({ bot: botSchema })),
  list: () =>
    apiRequest(
      "GET",
      BASE,
      z.object({ items: z.array(meetingSchema).catch([]) }),
    ),
  get: (id: string) => apiRequest("GET", `${BASE}/${id}`, detailSchema),
  search: (q: string) =>
    apiRequest(
      "GET",
      `${BASE}/search`,
      z.object({ items: z.array(hitSchema) }),
      {
        query: { q },
      },
    ),
  create: (input: NewMeeting) =>
    apiRequest("POST", BASE, meetingSchema, { body: input }),
  linkCustomer: (id: string, customerId: string) =>
    apiRequest("PATCH", `${BASE}/${id}/customer`, meetingSchema, {
      body: { customer_id: customerId },
    }),
  // A person sends the approved summary to the customer's conversation (once).
  shareSummary: (id: string, text: string) =>
    apiRequest(
      "POST",
      `${BASE}/${id}/share-summary`,
      z.object({
        message_id: z.string(),
        status: z.string().catch(""),
        again: z.boolean().catch(false),
      }),
      { body: { text } },
    ),
  // The answer comes only from this meeting's transcript; `sources` are the lines it cites.
  ask: (id: string, question: string) =>
    apiRequest(
      "POST",
      `${BASE}/${id}/ask`,
      z.object({
        found: z.boolean().catch(false),
        answer: z.string().catch(""),
        partial: z.boolean().catch(false),
        sources: z
          .array(
            z.object({
              ordinal: z.number(),
              speaker: z.string().catch(""),
              role: z.string().catch("unknown"),
              start_ms: z.number().catch(0),
              text: z.string().catch(""),
            }),
          )
          .catch([]),
      }),
      { body: { question }, timeoutMs: 60_000 },
    ),
  // What pi does in this meeting: nothing, suggest to the staff (listen), or talk with the person
  // on the link (speak). Switching away from speak mutes pi at once.
  setPiMode: (id: string, mode: PiMode) =>
    apiRequest(
      "PATCH",
      `${BASE}/${id}/pi-mode`,
      z.object({ pi_mode: z.enum(PI_MODES).catch("off") }),
      { body: { mode } },
    ),
  // Staff only: the next question to ask and the checklist so far, from the newest lines.
  pilotSuggest: (id: string, checklist: string[]) =>
    apiRequest(
      "POST",
      `${BASE}/${id}/pilot/suggest`,
      z.object({
        question: z.string().catch(""),
        lines_read: z.number().catch(0),
        checklist: z
          .array(
            z.object({
              text: z.string(),
              done: z.boolean().catch(false),
              refs: z.array(z.number()).catch([]),
            }),
          )
          .catch([]),
      }),
      { body: { checklist }, timeoutMs: 45_000 },
    ),
  setSpeakerRole: (id: string, speakerId: string, role: SpeakerRole) =>
    apiRequest("PATCH", `${BASE}/${id}/speakers/${speakerId}`, speakerSchema, {
      body: { role },
    }),
  importTranscript: (id: string, text: string) =>
    apiRequest(
      "POST",
      `${BASE}/${id}/transcript`,
      meetingSchema.extend({ lines: z.number(), speakers: z.number() }),
      { body: { text } },
    ),
  // One recorded part (a few minutes of audio) is transcribed inside the request. Sending the
  // same index again replaces that part, so a retry never duplicates words. Audio is not kept.
  uploadPart: (
    id: string,
    part: {
      index: number;
      offsetMs: number;
      durationMs: number;
      audio: Blob;
      keep?: boolean;
    },
  ) => {
    const form = new FormData();
    form.set("index", String(part.index));
    form.set("offset_ms", String(Math.round(part.offsetMs)));
    form.set("duration_ms", String(Math.round(part.durationMs)));
    form.set("file", part.audio, "part");
    if (part.keep) form.set("keep", "true");
    return apiRequest(
      "POST",
      `${BASE}/${id}/recording/parts`,
      z.object({
        part: z.number(),
        segments: z.number(),
        saved: z.boolean().catch(false),
      }),
      { body: form, timeoutMs: 120_000 },
    );
  },
  // Is a storage bucket connected (Settings -> Integrations)? Saving a recording needs one.
  storageConnected: () =>
    apiRequest(
      "GET",
      "/integrations/capabilities",
      z.object({ storage: z.boolean().catch(false) }),
    ),
  // Say yes to SAVING the recording (separate from recording it); the server keeps who and when.
  saveConsent: (id: string) =>
    apiRequest(
      "POST",
      `${BASE}/${id}/recording/save-consent`,
      z.object({ media_consent_at: z.string() }),
    ),
  // One part of the video (a couple of minutes), saved in the workspace's own storage.
  uploadVideo: (
    id: string,
    part: { index: number; offsetMs: number; durationMs: number; video: Blob },
  ) => {
    const form = new FormData();
    form.set("offset_ms", String(Math.round(part.offsetMs)));
    form.set("duration_ms", String(Math.round(part.durationMs)));
    form.set("file", part.video, "part");
    return apiRequest(
      "POST",
      `${BASE}/${id}/recording/media/video/${part.index}`,
      z.object({ kind: z.string(), part: z.number(), bytes: z.number() }),
      { body: form, timeoutMs: 180_000 },
    );
  },
  // The saved parts with short-lived links to play them (they expire after an hour).
  recording: (id: string) =>
    apiRequest(
      "GET",
      `${BASE}/${id}/recording`,
      z.object({
        retention_until: z.string().nullable().catch(null),
        parts: z
          .array(
            z.object({
              kind: z.enum(["audio", "video"]),
              index: z.number(),
              offset_ms: z.number().catch(0),
              duration_ms: z.number().catch(0),
              bytes: z.number().catch(0),
              mime: z.string().catch(""),
              url: z.string(),
            }),
          )
          .catch([]),
      }),
    ),
  // What could happen next, from the reviewed findings, and a draft recap. A proposal only.
  actionPlan: (id: string) =>
    apiRequest("GET", `${BASE}/${id}/action-plan`, actionPlanSchema),
  // A person sends the recap to the customer's conversation (once). Never automatic.
  sendRecap: (id: string, text: string) =>
    apiRequest(
      "POST",
      `${BASE}/${id}/send-recap`,
      z.object({
        message_id: z.string(),
        status: z.string().catch(""),
        again: z.boolean().catch(false),
      }),
      { body: { text } },
    ),
  // Chapters pi made from the transcript, and the key moments (approved findings at their time).
  chapters: (id: string) =>
    apiRequest("GET", `${BASE}/${id}/chapters`, chaptersSchema),
  // Makes (or remakes) the chapters: one model call, nothing is approved or sent.
  makeChapters: (id: string) =>
    apiRequest("POST", `${BASE}/${id}/chapters`, chaptersSchema, {
      timeoutMs: 90_000,
    }),
  // Live requirement mapping for one recorded part. Proposals only; best effort.
  analysePart: (id: string, index: number) =>
    apiRequest(
      "POST",
      `${BASE}/${id}/analyse/part/${index}`,
      z.object({ part: z.number(), insights: z.number(), dropped: z.number() }),
      { timeoutMs: 90_000 },
    ),
  // The transcript a page at a time, so a meeting of any length can be read to the end.
  transcriptPage: (id: string, offset: number) =>
    apiRequest(
      "GET",
      `${BASE}/${id}/transcript`,
      z.object({
        total: z.number(),
        next_offset: z.number().nullable(),
        segments: z.array(segmentSchema),
      }),
      { query: { offset, limit: 500 } },
    ),
  transcriptDownloadHref: (id: string) =>
    `${API_BASE}${BASE}/${id}/transcript/download`,
  // Designed documents after a meeting (the summary PDF and the deck), drawn from approved findings.
  documents: (id: string) =>
    apiRequest(
      "GET",
      `${BASE}/${id}/documents`,
      z.object({ items: z.array(documentSchema).catch([]) }),
    ),
  makeDocument: (id: string, kind: DocumentKind) =>
    apiRequest(
      "POST",
      `${BASE}/${id}/documents`,
      documentSchema.extend({ again: z.boolean().catch(false) }),
      { body: { kind } },
    ),
  approveDocument: (id: string, docId: string) =>
    apiRequest(
      "POST",
      `${BASE}/${id}/documents/${docId}/approve`,
      documentSchema,
    ),
  // A person sends an approved document to the customer's WhatsApp conversation (once).
  sendDocument: (id: string, docId: string) =>
    apiRequest(
      "POST",
      `${BASE}/${id}/documents/${docId}/send`,
      z.object({
        message_id: z.string(),
        status: z.string().catch(""),
        again: z.boolean().catch(false),
      }),
    ),
  deleteDocument: (id: string, docId: string) =>
    apiRequest<void>("DELETE", `${BASE}/${id}/documents/${docId}`, null),
  documentHref: (id: string, docId: string) =>
    `${API_BASE}${BASE}/${id}/documents/${docId}/download`,
  // The host's recorder says it has begun: the meeting's clock starts (once). Guests are placed
  // on this clock by the server.
  recordingStarted: (id: string) =>
    apiRequest(
      "POST",
      `${BASE}/${id}/recording/start`,
      z.object({ recording_started_at: z.string().nullable().catch(null) }),
    ),
  // The meeting link (people who open it record their own microphone into this meeting).
  inviteStatus: (id: string) =>
    apiRequest(
      "GET",
      `${BASE}/${id}/invite`,
      z.object({
        enabled: z.boolean().catch(false),
        open: z.boolean().catch(false),
        expires_at: z.string().nullable().catch(null),
        guests: z
          .array(
            z.object({
              id: z.string(),
              slot: z.number(),
              label: z.string(),
              joined_at: z.string(),
              removed: z.boolean().catch(false),
            }),
          )
          .catch([]),
      }),
    ),
  // The token comes back once and is never stored in clear: the page builds the link from it.
  createInvite: (id: string, input: { hours: number; max_guests: number }) =>
    apiRequest(
      "POST",
      `${BASE}/${id}/invite`,
      z.object({ token: z.string(), expires_at: z.string() }),
      { body: input },
    ),
  revokeInvite: (id: string) =>
    apiRequest(
      "DELETE",
      `${BASE}/${id}/invite`,
      z.object({ closed: z.number() }),
    ),
  removeGuest: (id: string, guestId: string) =>
    apiRequest(
      "DELETE",
      `${BASE}/${id}/guests/${guestId}`,
      z.object({ removed: z.boolean() }),
    ),
  completeRecording: (
    id: string,
    input: { duration_ms: number; parts: number; skipped: number },
  ) =>
    apiRequest(
      "POST",
      `${BASE}/${id}/recording/complete`,
      meetingSchema.extend({ skipped: z.number().catch(0) }),
      { body: input },
    ),
  // One call reads as many parts of the transcript as fit in about 40 seconds and saves them; the
  // answer says how far it got (`complete`, `done` of `total`). Use `analyseAll` to carry on until
  // the whole meeting is read.
  analyse: (id: string) =>
    apiRequest(
      "POST",
      `${BASE}/${id}/analyse`,
      meetingSchema.extend({
        insights: z.number(),
        dropped: z.number(),
        complete: z.boolean().catch(true),
        done: z.number().catch(0),
        total: z.number().catch(0),
      }),
      { timeoutMs: 120_000 },
    ),
  // Keeps calling `analyse` until every part is read. When a provider is rate-limited a call may
  // read nothing: it waits and asks again, and gives up only after several calls in a row got
  // nowhere (what was read stays saved, so pressing the button again carries on).
  analyseAll: async (
    id: string,
    onProgress?: (done: number, total: number) => void,
  ) => {
    let stalls = 0;
    let best = -1;
    for (let round = 0; round < 60; round++) {
      try {
        const r = await meetingIntelService.analyse(id);
        onProgress?.(r.done, r.total);
        if (r.complete) return r;
        if (r.done > best) {
          best = r.done;
          stalls = 0;
        } else stalls += 1;
      } catch (e) {
        stalls += 1;
        if (stalls >= 5) throw e;
      }
      if (stalls >= 5)
        throw new ApiError(
          502,
          "MEETING_ANALYSIS_FAILED",
          undefined,
          "The analysis could not be completed; try again",
        );
      await new Promise((r) => setTimeout(r, stalls === 0 ? 1500 : 15_000));
    }
    throw new ApiError(
      502,
      "MEETING_ANALYSIS_FAILED",
      undefined,
      "The analysis could not be completed; try again",
    );
  },
  approve: (id: string, insightId: string, editedText = "") =>
    apiRequest(
      "POST",
      `${BASE}/${id}/insights/${insightId}/approve`,
      approvedSchema,
      { body: { edited_text: editedText } },
    ),
  reject: (id: string, insightId: string) =>
    apiRequest(
      "POST",
      `${BASE}/${id}/insights/${insightId}/reject`,
      insightSchema,
    ),
  remove: (id: string) =>
    apiRequest("DELETE", `${BASE}/${id}`, z.object({ deleted: z.boolean() })),
};

/** The feature is off until the workspace switches it on (response_rules.brain.meeting_intel). */
export function isSwitchedOff(error: unknown): boolean {
  return error instanceof ApiError && error.code === "MEETING_INTEL_OFF";
}

/** The action plan is off until brain.meeting_actions is switched on. */
export function isPlanOff(error: unknown): boolean {
  return error instanceof ApiError && error.code === "MEETING_ACTIONS_OFF";
}

/** "1:05" for a position in a recording; "" when the transcript has no timing (an import). */
export function clock(ms: number): string {
  if (!ms || ms < 0) return "";
  const total = Math.floor(ms / 1000);
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

/** What approving this insight will do, said before the reviewer clicks (mirrors brain_bridge.py). */
export function approvalEffect(insight: Insight): string {
  const stated = insight.basis === "stated";
  if (stated && insight.kind === "problem")
    return "Added to the customer's problem list, with their own words as evidence.";
  if (stated && (insight.kind === "decision" || insight.kind === "commitment"))
    return "Saved to the customer's memory as a decision.";
  if (
    ["action", "next_step", "question"].includes(insight.kind) &&
    insight.basis !== "estimate"
  )
    return "Sent to Requests for your team.";
  return stated
    ? "Marked as reviewed."
    : "Marked as reviewed. It stays pi's own conclusion and is never saved as something the customer said.";
}
