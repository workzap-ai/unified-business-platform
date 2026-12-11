"use client";

import { useState } from "react";
import { Copy, ListChecks, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardBody } from "@/components/ui/display";
import { Notice } from "@/components/app/states";
import { Textarea } from "@/components/ui/input";
import { useScopedMutation, useScopedQuery } from "@/hooks/use-scoped";
import { ApiError } from "@/services/api-client";
import {
  isPlanOff,
  meetingIntelService,
  type PlanLine,
} from "../meeting-intel-service";

/**
 * Next steps from a reviewed meeting: what could happen, with the transcript lines each one came
 * from, and a draft recap. It is a proposal only. Nothing here runs a tool, and nothing is sent
 * until a person presses "Send to customer" (through the inbox's own reply path: the chat must be
 * taken over and the customer must have written in the last 24 hours). It only shows what your team already approved. Findings pi
 * inferred are listed apart as suggestions and never become a step.
 *
 * Backend: apps/api/app/modules/pi_meetings/action_plan_routes.py (switched on by
 * response_rules.brain.meeting_actions; the panel stays hidden until then).
 */

const KIND_LABELS: Record<string, string> = {
  action: "Action",
  commitment: "Commitment",
  next_step: "Next step",
  decision: "Decision",
  question: "Question",
};

const HOW: Record<string, string> = {
  create_staff_task: "Would become a team task",
  schedule_followup: "Would become a timed follow-up",
  write_note: "Would be kept as a note",
};

const REFUSED: Record<string, string> = {
  TAKEOVER_REQUIRED:
    "Take over the customer's conversation in the inbox first, then send.",
  MESSAGE_WINDOW_CLOSED:
    "The customer has not written in the last 24 hours, so WhatsApp does not allow a free message. Ask them to write first.",
  MEETING_RECAP_REFUSED:
    "A recap cannot carry a price, a question, an exclamation mark or an emoji.",
  MEETING_NO_CONVERSATION: "This customer has no conversation to send to.",
};

function jump(line: number) {
  const target = document.getElementById(`line-${line}`);
  if (target) {
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    target.focus({ preventScroll: true });
  }
}

function Row({ line }: { line: PlanLine }) {
  const how = HOW[line.tool] ?? line.note;
  return (
    <li className="rounded-lg border border-border p-2.5">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
        <span className="font-medium text-foreground">
          {KIND_LABELS[line.kind] ?? line.kind}
        </span>
        {line.owner && <span>{line.owner}</span>}
        {line.due && <span>due {line.due}</span>}
      </div>
      <p className="mt-1 text-sm">{line.text}</p>
      <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
        {how && <span>{how}</span>}
        {line.refs.map((r) => (
          <button
            key={r}
            type="button"
            onClick={() => jump(r)}
            className="underline underline-offset-2 hover:text-foreground focus-visible:outline-2"
          >
            line {r + 1}
          </button>
        ))}
      </div>
    </li>
  );
}

export function MeetingActionPlan({
  meetingId,
  canSend,
}: {
  meetingId: string;
  canSend: boolean;
}) {
  const query = useScopedQuery(
    ["pi", "meeting-intel", meetingId, "action-plan"],
    () => meetingIntelService.actionPlan(meetingId),
    { retry: false },
  );
  const [copied, setCopied] = useState<"" | "yes" | "no">("");
  const [edited, setEdited] = useState<string | null>(null);
  const send = useScopedMutation(
    (words: string) => meetingIntelService.sendRecap(meetingId, words),
    { toastErrors: false },
  );
  if (query.isError && isPlanOff(query.error)) return null;
  const plan = query.data;
  if (query.isPending || !plan) return null;
  if (
    plan.lines.length === 0 &&
    plan.suggestions.length === 0 &&
    !plan.recap_draft
  ) {
    return null;
  }

  const shown = edited ?? plan.recap_draft;
  const failure =
    send.error instanceof ApiError
      ? (REFUSED[send.error.code ?? ""] ?? "Could not send. Try again.")
      : send.error
        ? "Could not send. Try again."
        : "";

  async function copy() {
    try {
      await navigator.clipboard.writeText(shown);
      setCopied("yes");
    } catch {
      setCopied("no");
    }
  }

  return (
    <Card>
      <CardBody className="space-y-3">
        <div>
          <h2 className="flex items-center gap-1.5 text-sm font-semibold">
            <ListChecks className="size-4" aria-hidden /> Next steps from this
            meeting
          </h2>
          <p className="mt-0.5 text-xs text-muted-foreground">
            A proposal from the findings you approved. Nothing has run and
            nothing has been sent.
          </p>
        </div>
        {plan.lines.length > 0 && (
          <ul className="space-y-2" aria-label="Proposed next steps">
            {plan.lines.map((l, i) => (
              <Row key={`${l.kind}-${i}`} line={l} />
            ))}
          </ul>
        )}
        {plan.suggestions.length > 0 && (
          <div>
            <h3 className="text-xs font-medium text-muted-foreground">
              Suggestions from pi (never turned into steps)
            </h3>
            <ul className="mt-1 space-y-1 text-sm">
              {plan.suggestions.map((l, i) => (
                <li key={`${l.kind}-s${i}`}>{l.text}</li>
              ))}
            </ul>
          </div>
        )}
        {plan.recap_draft && (
          <div>
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-xs font-medium text-muted-foreground">
                Draft recap for the customer
              </h3>
              <Button variant="secondary" onClick={copy}>
                <Copy /> Copy
              </Button>
            </div>
            <Textarea
              aria-label="Recap the customer will read"
              className="mt-1"
              rows={8}
              maxLength={900}
              value={shown}
              onChange={(e) => setEdited(e.target.value)}
              disabled={Boolean(send.data)}
            />
            {canSend &&
              (send.data ? (
                <Notice tone="success">
                  {send.data.again
                    ? "This recap was already sent."
                    : "Queued. It goes to the customer's WhatsApp now; the inbox shows if it was delivered."}
                </Notice>
              ) : (
                <div className="mt-2 space-y-2">
                  {failure && <Notice tone="warning">{failure}</Notice>}
                  <Button
                    loading={send.isPending}
                    disabled={send.isPending || shown.trim().length === 0}
                    onClick={() => send.mutate(shown.trim())}
                  >
                    <Send /> Send to customer
                  </Button>
                  <p className="text-xs text-muted-foreground">
                    Phone, card and ID numbers are taken out. Nothing is sent
                    until you press the button.
                  </p>
                </div>
              ))}
            <div role="status" aria-live="polite">
              {copied === "yes" && (
                <Notice tone="info">Copied. Review it before you send.</Notice>
              )}
              {copied === "no" && (
                <Notice tone="danger">
                  Copying was blocked. Select the text and copy it by hand.
                </Notice>
              )}
            </div>
          </div>
        )}
      </CardBody>
    </Card>
  );
}
