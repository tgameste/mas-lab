//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { useQuery } from "@tanstack/react-query";

import { apiJson } from "@/api/client";

export type StepKind = "action" | "ask" | "navigate" | "approval";
export type RunStatus = "running" | "awaiting_approval" | "completed" | "failed" | "cancelled";
export type StepStatus =
  | "pending"
  | "running"
  | "awaiting_approval"
  | "completed"
  | "failed"
  | "skipped"
  | "cancelled";

export interface WorkflowInput {
  name: string;
  description: string;
  required: boolean;
  default: string | null;
}

export interface WorkflowSummary {
  name: string;
  title: string;
  description: string;
  command: string | null;
  requires: ("library" | "app")[];
  inputs: WorkflowInput[];
  steps: { id: string; title: string; kind: StepKind; writes: boolean }[];
  library: string;
  /** A drop workflow starts when an object of type `object` is dropped onto one of type `onto`. */
  /** The canvas objects that start it: an ``object`` dropped onto an ``onto``, or one ``object`` on its own. */
  accepts?: { object: string; onto?: string | null } | null;
}

/** A sales or marketing thing a tool returned: a contact, company, event, Gong flow, offer… */
export interface CanvasObject {
  key: string;
  type: string;
  id: string;
  title: string;
  subtitle: string;
  fields: Record<string, unknown>;
  source: Record<string, string>;
}

export interface CanvasItem {
  id: string;
  kind: "object" | "run";
  object?: CanvasObject;
  run_id?: string;
  x: number;
  y: number;
}

export interface Drop {
  subject: CanvasObject;
  target?: CanvasObject;
}

/** Drag payload type for object tiles. */
export const OBJECT_MIME = "application/x-mas-object";

export interface StepRun {
  id: string;
  title: string;
  kind: StepKind;
  action: string | null;
  writes: boolean;
  needs_approval: boolean;
  message: string | null;
  status: StepStatus;
  output: unknown;
  error: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface WorkflowRun {
  id: string;
  workflow: string;
  title: string;
  library: string;
  adhoc: boolean;
  origin: "user" | "assistant";
  session_id: string;
  inputs: Record<string, string>;
  context: Record<string, string>;
  status: RunStatus;
  error: string;
  summary: string;
  steps: StepRun[];
  created_at: string;
  updated_at: string;
  read: boolean;
  /** Empty (`{}`) for a run that was not started by a drop. */
  drop?: Drop | Record<string, never> | null;
  objects?: CanvasObject[];
}

export interface AssistantNotification {
  run_id: string;
  title: string;
  status: RunStatus;
  message: string;
  at: string;
  read: boolean;
}

export interface AssistantContextValue {
  library?: string;
  app?: string;
  page?: string;
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export const ACTIVE_STATES: RunStatus[] = ["running", "awaiting_approval"];

/** The AI Canvas page, under the current scope. */
export const ASSISTANT_CANVAS_PATH = "assistant";

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const assistantKeys = {
  workflows: ["assistant", "workflows"] as const,
  runs: ["assistant", "runs"] as const,
  notifications: ["assistant", "notifications"] as const,
};

export function fetchWorkflows() {
  return apiJson<{ workflows: WorkflowSummary[]; problems: string[] }>("/api/assistant/workflows");
}

export function startChat(body: {
  message: string;
  session_id?: string;
  context: AssistantContextValue;
  history: ChatTurn[];
}) {
  return apiJson<{ job_id: string; status: string; session_id: string }>(
    "/api/assistant/chat",
    json(body),
  );
}

export interface ChatJob {
  status: string;
  response?: string;
  error_message?: string;
  error?: string | null;
  error_detail?: string;
}

export function fetchChatJob(jobId: string) {
  return apiJson<ChatJob>(`/api/jobs/${encodeURIComponent(jobId)}`);
}

export function startRun(body: {
  workflow: string;
  inputs: Record<string, string>;
  context: AssistantContextValue;
  session_id?: string;
  drop?: Drop;
}) {
  return apiJson<WorkflowRun>("/api/assistant/runs", json(body));
}

export function fetchCanvas(sessionId: string) {
  return apiJson<{ items: CanvasItem[] }>(`/api/assistant/canvas?session_id=${encodeURIComponent(sessionId)}`);
}

export function saveCanvas(sessionId: string, items: CanvasItem[]) {
  return apiJson<{ items: CanvasItem[] }>(`/api/assistant/canvas?session_id=${encodeURIComponent(sessionId)}`, {
    ...json({ items }),
    method: "PUT",
  });
}

/** Workflows that start when `subject` is dropped onto `target`. */
export function dropWorkflows(workflows: WorkflowSummary[], subject: CanvasObject, target: CanvasObject) {
  return workflows.filter((w) => w.accepts?.object === subject.type && w.accepts?.onto === target.type);
}

/** Workflows that start from this one tile. */
export function tileWorkflows(workflows: WorkflowSummary[], object: CanvasObject) {
  return workflows.filter((w) => w.accepts?.object === object.type && !w.accepts.onto);
}

/** What this tile can be dropped on, or have dropped on it, and the workflow that drop starts. */
export function dropHints(workflows: WorkflowSummary[], object: CanvasObject) {
  return workflows.flatMap((w) => {
    const a = w.accepts;
    if (!a?.onto) return [];
    if (a.object === object.type) return [{ workflow: w, hint: `Drop it on ${article(a.onto)}` }];
    if (a.onto === object.type) return [{ workflow: w, hint: `Drop ${article(a.object)} on it` }];
    return [];
  });
}

function article(type: string) {
  return `${/^[aeiou]/.test(type) ? "an" : "a"} ${type}`;
}

export function fetchRuns() {
  return apiJson<{ runs: WorkflowRun[] }>("/api/assistant/runs");
}

export type RunDecision = "approve" | "reject" | "cancel" | "retry";

export function decideRun(runId: string, decision: RunDecision) {
  return apiJson<WorkflowRun>(
    `/api/assistant/runs/${encodeURIComponent(runId)}/${decision}`,
    json(decision === "reject" ? { reason: "rejected in the UI" } : {}),
  );
}

export function fetchNotifications() {
  return apiJson<{ notifications: AssistantNotification[] }>("/api/assistant/notifications");
}

export function markNotificationsRead(runIds?: string[]) {
  return apiJson<{ ok: boolean }>("/api/assistant/notifications/read", json({ run_ids: runIds ?? null }));
}

export function useWorkflows() {
  return useQuery({ queryKey: assistantKeys.workflows, queryFn: fetchWorkflows, staleTime: 30_000 });
}

export function useRuns() {
  return useQuery({
    queryKey: assistantKeys.runs,
    queryFn: fetchRuns,
    select: (data) => data.runs,
    refetchInterval: (query) =>
      query.state.data?.runs.some((r) => ACTIVE_STATES.includes(r.status)) ? 1_500 : 10_000,
  });
}

export function useNotifications() {
  return useQuery({
    queryKey: assistantKeys.notifications,
    queryFn: fetchNotifications,
    select: (data) => data.notifications,
    refetchInterval: 5_000,
  });
}

/** Missing context a workflow needs, as text for its card ("Needs an open app."). */
export function missingRequirements(workflow: WorkflowSummary, context: AssistantContextValue): string[] {
  return workflow.requires.filter((need) => !context[need]);
}

/** Inputs the user still has to type: required, and not supplied by the page context. */
export function inputsToAsk(workflow: WorkflowSummary, context: AssistantContextValue): WorkflowInput[] {
  return workflow.inputs.filter(
    (input) =>
      input.required && !input.default && !(input.name in context && context[input.name as keyof AssistantContextValue]),
  );
}

/**
 * Parse "/run What is the weather?" into a workflow and its first missing input.
 * Returns null when the text is not a known slash command.
 */
export function parseSlashCommand(
  text: string,
  workflows: WorkflowSummary[],
  context: AssistantContextValue,
): { workflow: WorkflowSummary; inputs: Record<string, string> } | null {
  const match = /^(\/[a-z0-9-]+)(?:\s+([\s\S]*))?$/.exec(text.trim());
  if (!match) return null;
  const workflow = workflows.find((w) => w.command === match[1]);
  if (!workflow) return null;
  const rest = (match[2] ?? "").trim();
  const ask = inputsToAsk(workflow, context);
  const inputs: Record<string, string> = {};
  if (rest && ask.length > 0) inputs[ask[0].name] = rest;
  return { workflow, inputs };
}
