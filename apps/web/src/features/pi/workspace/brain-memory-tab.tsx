"use client";

import { useState } from "react";
import { Brain, Trash2 } from "lucide-react";
import { Badge, Card, CardBody } from "@/components/ui/display";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/input";
import { EmptyState, ErrorState } from "@/components/app/states";
import { useScopedMutation, useScopedQuery } from "@/hooks/use-scoped";
import { useSession } from "@/features/auth/session-provider";
import { ConfirmDialog } from "../agents/confirm-dialog";
import { MIN_QUERY, memoryService, type Memory } from "../memory-service";

const KEY = ["pi", "memory-search"];

export function MemoryTab() {
  const { can } = useSession();
  const [draft, setDraft] = useState("");
  const [term, setTerm] = useState("");
  const [history, setHistory] = useState(false);
  const [removing, setRemoving] = useState<Memory | null>(null);
  const canEdit = can("pi.memory.read") && can("pi.inbox.reply");

  const results = useScopedQuery(
    [...KEY, term, history],
    () => memoryService.search(term, history),
    { enabled: can("pi.memory.read") && term.length >= MIN_QUERY },
  );
  const remove = useScopedMutation((m: Memory) => memoryService.remove(m.id), {
    invalidate: [KEY],
    success: () => "Removed from pi's memory, with every earlier version",
    error: "Couldn't remove this memory.",
    onSuccess: () => setRemoving(null),
  });

  if (!can("pi.memory.read"))
    return (
      <EmptyState
        icon={Brain}
        title="No access to memory"
        description="Ask an admin for the permission to view customer memory."
      />
    );

  return (
    <div className="space-y-4">
      <Card>
        <CardBody className="space-y-3">
          <p className="text-[13px] text-muted-foreground">
            Search what pi remembers about customers. A correction keeps the
            earlier wording as a version; removing a memory removes all of its
            versions for good.
          </p>
          <form
            className="flex flex-wrap items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              setTerm(draft.trim());
            }}
          >
            <Input
              aria-label="Search memory"
              className="max-w-sm"
              placeholder="Search what pi remembers"
              value={draft}
              maxLength={100}
              onChange={(e) => setDraft(e.target.value)}
            />
            <Button type="submit" disabled={draft.trim().length < MIN_QUERY}>
              Search
            </Button>
            <label className="flex items-center gap-1.5 text-[13px]">
              <input
                type="checkbox"
                checked={history}
                onChange={(e) => setHistory(e.target.checked)}
              />
              Include earlier versions
            </label>
          </form>
        </CardBody>
      </Card>
      {term.length < MIN_QUERY ? (
        <EmptyState
          icon={Brain}
          title="Search to begin"
          description={`Type at least ${MIN_QUERY} letters of what pi may remember.`}
        />
      ) : results.isError ? (
        <ErrorState
          error={results.error}
          onRetry={() => void results.refetch()}
        />
      ) : results.isPending ? (
        <div className="h-24 animate-pulse rounded-xl bg-surface-sunken" />
      ) : results.data.items.length === 0 ? (
        <EmptyState
          icon={Brain}
          title="No memory matches"
          description={`Nothing found for "${results.data.query}".`}
        />
      ) : (
        <ul className="space-y-2">
          {results.data.items.map((m) => (
            <li key={m.id}>
              <MemoryRow
                memory={m}
                canEdit={canEdit}
                onRemove={() => setRemoving(m)}
              />
            </li>
          ))}
        </ul>
      )}
      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(o) => !o && setRemoving(null)}
        title="Remove this memory?"
        description="pi forgets it and every earlier wording of it. This cannot be undone."
        confirmLabel="Remove"
        pending={remove.isPending}
        onConfirm={() => removing && remove.mutate(removing)}
      />
    </div>
  );
}

function MemoryRow({
  memory,
  canEdit,
  onRemove,
}: {
  memory: Memory;
  canEdit: boolean;
  onRemove: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(memory.content);
  const [showVersions, setShowVersions] = useState(false);
  const current = memory.status === "active";
  const versions = useScopedQuery(
    ["pi", "memory-history", memory.id],
    () => memoryService.history(memory.id),
    { enabled: showVersions },
  );
  const save = useScopedMutation(
    (content: string) => memoryService.correct(memory.id, content),
    {
      invalidate: [KEY, ["pi", "memory-history"]],
      success: () => "Corrected. The earlier wording is kept as a version.",
      error: "Couldn't correct this memory.",
      onSuccess: () => setEditing(false),
    },
  );
  return (
    <Card>
      <CardBody className="space-y-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[13px] font-medium">
            {memory.customer_name ?? "Customer"}
          </span>
          <Badge tone={current ? "success" : "neutral"}>
            {current ? "Current" : "Earlier version"}
          </Badge>
          <Badge tone="neutral">v{memory.version}</Badge>
          <Badge tone="neutral">{memory.kind}</Badge>
        </div>
        {editing ? (
          <div className="space-y-2">
            <Textarea
              aria-label="Corrected memory"
              value={text}
              maxLength={500}
              onChange={(e) => setText(e.target.value)}
            />
            <div className="flex gap-2">
              <Button
                size="sm"
                loading={save.isPending}
                disabled={!text.trim() || text.trim() === memory.content}
                onClick={() => save.mutate(text.trim())}
              >
                Save correction
              </Button>
              <Button
                size="sm"
                variant="secondary"
                disabled={save.isPending}
                onClick={() => {
                  setText(memory.content);
                  setEditing(false);
                }}
              >
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <p className="text-[13px]">{memory.content}</p>
        )}
        <div className="flex flex-wrap gap-2">
          <Button
            size="xs"
            variant="secondary"
            aria-expanded={showVersions}
            onClick={() => setShowVersions((v) => !v)}
          >
            {showVersions ? "Hide versions" : "Show versions"}
          </Button>
          {canEdit && current && !editing && (
            <Button
              size="xs"
              variant="secondary"
              onClick={() => setEditing(true)}
            >
              Correct
            </Button>
          )}
          {canEdit && (
            <Button size="xs" variant="danger" onClick={onRemove}>
              <Trash2 aria-hidden /> Remove
            </Button>
          )}
        </div>
        {showVersions &&
          (versions.isError ? (
            <p className="text-[12px] text-danger">
              Couldn&apos;t load versions.
            </p>
          ) : versions.isPending ? (
            <div className="h-10 animate-pulse rounded-md bg-surface-sunken" />
          ) : (
            <ol className="space-y-1 border-l border-border pl-3">
              {versions.data.versions.map((v) => (
                <li key={v.id} className="text-[12px]">
                  <span className="font-medium">v{v.version}</span>{" "}
                  {v.status === "active" ? "(current) " : ""}
                  <span className="text-muted-foreground">
                    {v.created_at.slice(0, 10)}
                  </span>
                  <br />
                  {v.content}
                </li>
              ))}
            </ol>
          ))}
      </CardBody>
    </Card>
  );
}
