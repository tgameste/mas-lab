//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { stringify } from "yaml";

export type FlowKind = "agent" | "app";
export type AgentRole = "coordinator" | "specialist";
export type Protocol = "none" | "accord" | "concord";
export type GovernanceControl = "none" | "hardened" | "hitl";
export type TriggerMode = "on_demand" | "schedule";
export type Cadence = "daily" | "weekdays" | "hourly";

/** A capability a blueprint asks for, matched by name against what the scope offers. */
export interface CapabilityNeed {
  label: string;
  kind: "tool" | "skill";
  names: string[];
}

export interface DraftAgent {
  id: string;
  role: AgentRole;
  description: string;
  instructions: string;
  model: string;
  temperature: number;
  tools: string[];
  skills: string[];
  needs: CapabilityNeed[];
}

export interface DraftTrigger {
  mode: TriggerMode;
  cadence: Cadence;
  time: string;
  timezone: string;
}

export interface SpecDraft {
  kind: FlowKind;
  blueprintId: string;
  prompt: string;
  name: string;
  description: string;
  intent: string;
  agents: DraftAgent[];
  protocol: Protocol;
  governance: GovernanceControl;
  trigger: DraftTrigger;
  sampleQuery: string;
}

export interface Available {
  tools: string[];
  skills: string[];
}

export interface UnresolvedNeed {
  agentId: string;
  need: CapabilityNeed;
}

export type DraftSection =
  | "overview"
  | "agents"
  | "capabilities"
  | "collaboration"
  | "governance"
  | "trigger";

export interface DraftIssue {
  section: DraftSection;
  severity: "error" | "warning";
  message: string;
}

export const GOVERNANCE_CONTROLS: Record<
  GovernanceControl,
  { label: string; control: string | null; description: string }
> = {
  none: {
    label: "Runtime defaults",
    control: null,
    description: "No Control is attached. Destructive tools follow the runtime's block-destructive default.",
  },
  hardened: {
    label: "Hardened",
    control: "with-hardened",
    description:
      "Blocks undeclared tools and peers, caps LLM and tool calls, and retries transient engine errors.",
  },
  hitl: {
    label: "Human approval",
    control: "hitl-on-tool",
    description: "A person approves each tool call before it runs. Use it for agents that send or change things.",
  },
};

export const PROTOCOL_SKILLS: Record<Exclude<Protocol, "none">, { initiator: string; receiver: string }> = {
  accord: { initiator: "accord-initiator", receiver: "accord-receiver" },
  concord: { initiator: "concord-initiator", receiver: "concord-receiver" },
};

/** Tools the protocol initiator skills call to run their bundled scripts. */
const PROTOCOL_SCRIPT_NEEDS: CapabilityNeed[] = [
  { label: "Run skill scripts", kind: "tool", names: ["run-skill-script"] },
  { label: "Read skill files", kind: "tool", names: ["skill-access"] },
];

export function slugId(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

function refName(ref: string): string {
  const idx = ref.lastIndexOf(":");
  return idx >= 0 ? ref.slice(idx + 1) : ref;
}

/** First ref in `refs` whose name part equals one of `names`. */
export function matchRef(refs: string[], names: string[]): string | undefined {
  for (const name of names) {
    const hit = refs.find((ref) => refName(ref) === name);
    if (hit) return hit;
  }
  return undefined;
}

export function protocolNeeds(protocol: Protocol, role: AgentRole): CapabilityNeed[] {
  if (protocol === "none") return [];
  const skills = PROTOCOL_SKILLS[protocol];
  if (role === "coordinator") {
    return [
      { label: `${protocol.toUpperCase()} initiator`, kind: "skill", names: [skills.initiator] },
      ...PROTOCOL_SCRIPT_NEEDS,
    ];
  }
  return [{ label: `${protocol.toUpperCase()} receiver`, kind: "skill", names: [skills.receiver] }];
}

/** Needs of one agent including those implied by the collaboration protocol. */
export function allNeeds(draft: SpecDraft, agent: DraftAgent): CapabilityNeed[] {
  const protocol = draft.kind === "app" ? draft.protocol : "none";
  return [...agent.needs, ...protocolNeeds(protocol, agent.role)];
}

/** Capabilities the agent ends up with: what was picked plus what its needs resolve to. */
export function resolvedCapabilities(
  draft: SpecDraft,
  agent: DraftAgent,
  available: Available,
): { tools: string[]; skills: string[]; unresolved: CapabilityNeed[] } {
  const tools = [...agent.tools];
  const skills = [...agent.skills];
  const unresolved: CapabilityNeed[] = [];
  for (const need of allNeeds(draft, agent)) {
    const pool = need.kind === "tool" ? available.tools : available.skills;
    const ref = matchRef(pool, need.names);
    const target = need.kind === "tool" ? tools : skills;
    if (!ref) unresolved.push(need);
    else if (!target.includes(ref)) target.push(ref);
  }
  return { tools, skills, unresolved };
}

export function unresolvedNeeds(draft: SpecDraft, available: Available): UnresolvedNeed[] {
  return draft.agents.flatMap((agent) =>
    resolvedCapabilities(draft, agent, available).unresolved.map((need) => ({ agentId: agent.id, need })),
  );
}

export function coordinatorOf(draft: SpecDraft): DraftAgent | undefined {
  return draft.agents.find((a) => a.role === "coordinator") ?? draft.agents[0];
}

export function cronFor(trigger: DraftTrigger): string {
  const [hh = "0", mm = "0"] = trigger.time.split(":");
  const hour = String(Number(hh));
  const minute = String(Number(mm));
  switch (trigger.cadence) {
    case "hourly":
      return `${minute} * * * *`;
    case "weekdays":
      return `${minute} ${hour} * * 1-5`;
    case "daily":
    default:
      return `${minute} ${hour} * * *`;
  }
}

export function buildAgentManifest(
  draft: SpecDraft,
  agent: DraftAgent,
  available: Available,
): Record<string, unknown> {
  const { tools, skills } = resolvedCapabilities(draft, agent, available);
  const spec: Record<string, unknown> = {
    description: agent.description.trim() || `${agent.id} (${agent.role})`,
  };
  if (agent.model) {
    spec.models = [{ id: "main", model: agent.model, temperature: agent.temperature }];
  }
  if (tools.length > 0) spec.tools = tools;
  if (skills.length > 0) spec.skills = skills;
  const context: Record<string, string> = {};
  if (agent.instructions.trim()) context.role = agent.instructions.trim();
  if (agent.role === "coordinator" || draft.agents.length === 1) {
    if (draft.intent.trim()) context.intent = draft.intent.trim();
  }
  if (Object.keys(context).length > 0) spec.context = context;
  return {
    apiVersion: "mas/v1",
    kind: "Agent",
    metadata: { name: agent.id },
    spec,
  };
}

export function buildMasManifest(draft: SpecDraft): Record<string, unknown> {
  const entry = coordinatorOf(draft);
  const specialists = draft.agents.filter((a) => a.id !== entry?.id).map((a) => a.id);
  const nodes = draft.agents.map((agent) => {
    const node: Record<string, unknown> = { id: agent.id, role: agent.role };
    if (agent.id === entry?.id && specialists.length > 0) node.delegates_to = specialists;
    return node;
  });

  const studio: Record<string, unknown> = {
    blueprint: draft.blueprintId,
    flow: draft.kind,
    prompt: draft.prompt,
  };
  const control = GOVERNANCE_CONTROLS[draft.governance].control;
  if (control) studio.controls = [control];
  if (draft.kind === "app" && draft.protocol !== "none") studio.protocol = draft.protocol;
  studio.trigger =
    draft.trigger.mode === "schedule"
      ? { mode: "schedule", cron: cronFor(draft.trigger), timezone: draft.trigger.timezone }
      : { mode: "on_demand" };

  const metadata: Record<string, unknown> = { name: draft.name };
  if (draft.description.trim()) metadata.description = draft.description.trim();

  const manifest: Record<string, unknown> = {
    apiVersion: "mas/v1",
    kind: "MAS",
    metadata,
  };
  if (draft.intent.trim()) manifest.intent = { summary: draft.intent.trim() };
  manifest.spec = {
    agency: { agents: draft.agents.map((a) => ({ id: a.id, ref: `${a.id}.agent` })) },
    workflow: { entry: entry?.id ?? "", nodes },
  };
  manifest["x-studio"] = studio;
  return manifest;
}

/** YAML map in the canvas builder's shape: `mas` plus one `agent:<id>` per agent. */
export function generateYamlMap(draft: SpecDraft, available: Available): Record<string, string> {
  const map: Record<string, string> = { mas: stringify(buildMasManifest(draft)) };
  for (const agent of draft.agents) {
    map[`agent:${agent.id}`] = stringify(buildAgentManifest(draft, agent, available));
  }
  return map;
}

export function draftIssues(draft: SpecDraft, available: Available): DraftIssue[] {
  const issues: DraftIssue[] = [];
  if (!draft.name) {
    issues.push({ section: "overview", severity: "error", message: "Give it a name." });
  } else if (draft.name !== slugId(draft.name)) {
    issues.push({
      section: "overview",
      severity: "error",
      message: "Use lowercase letters, digits and dashes in the name.",
    });
  }
  if (!draft.intent.trim()) {
    issues.push({ section: "overview", severity: "warning", message: "Describe what it is for." });
  }

  if (draft.agents.length === 0) {
    issues.push({ section: "agents", severity: "error", message: "Add at least one agent." });
  }
  const ids = draft.agents.map((a) => a.id);
  if (ids.some((id) => !id || id !== slugId(id))) {
    issues.push({
      section: "agents",
      severity: "error",
      message: "Agent ids use lowercase letters, digits and dashes.",
    });
  }
  if (new Set(ids).size !== ids.length) {
    issues.push({ section: "agents", severity: "error", message: "Agent ids must be unique." });
  }
  if (draft.kind === "app" && draft.agents.filter((a) => a.role === "coordinator").length !== 1) {
    issues.push({ section: "agents", severity: "error", message: "An app needs exactly one coordinator." });
  }
  if (draft.agents.some((a) => !a.instructions.trim())) {
    issues.push({ section: "agents", severity: "warning", message: "Every agent should have instructions." });
  }
  if (draft.agents.some((a) => !a.model)) {
    issues.push({ section: "capabilities", severity: "error", message: "Pick a model for every agent." });
  }

  for (const { agentId, need } of unresolvedNeeds(draft, available)) {
    issues.push({
      section: need.names.some((n) => n.startsWith("accord") || n.startsWith("concord"))
        ? "collaboration"
        : "capabilities",
      severity: "warning",
      message: `${agentId}: "${need.label}" is not available in this scope.`,
    });
  }

  if (draft.kind === "app" && draft.protocol !== "none") {
    const specialists = draft.agents.filter((a) => a.role === "specialist").length;
    const min = draft.protocol === "accord" ? 2 : 1;
    if (specialists < min) {
      issues.push({
        section: "collaboration",
        severity: "error",
        message: `${draft.protocol.toUpperCase()} needs at least ${min} specialist${min > 1 ? "s" : ""}.`,
      });
    }
  }

  if (draft.trigger.mode === "schedule") {
    if (!/^\d{1,2}:\d{2}$/.test(draft.trigger.time)) {
      issues.push({ section: "trigger", severity: "error", message: "Use HH:MM for the time." });
    }
    issues.push({
      section: "trigger",
      severity: "warning",
      message: "The schedule is recorded in the manifest; the runtime does not start runs on it yet.",
    });
  }
  return issues;
}
