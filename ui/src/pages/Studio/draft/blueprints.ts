//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import type {
  AgentRole,
  CapabilityNeed,
  DraftTrigger,
  FlowKind,
  GovernanceControl,
  Protocol,
  SpecDraft,
} from "./agentDraft";

export interface SlotOption {
  value: string;
  label: string;
}

export interface BlueprintSlot {
  id: string;
  label: string;
  options: SlotOption[];
}

export interface BlueprintAgent {
  id: string;
  role: AgentRole;
  description: string;
  instructions: string;
  temperature?: number;
  needs: CapabilityNeed[];
}

/** An approved prompt: the only way into the Shape flow in a governed environment. */
export interface Blueprint {
  id: string;
  kind: FlowKind;
  title: string;
  prompt: string;
  name: string;
  description: string;
  intent: string;
  slots: BlueprintSlot[];
  agents: BlueprintAgent[];
  protocol: Protocol;
  governance: GovernanceControl;
  trigger: DraftTrigger;
  /** A request that exercises the blueprint even when its external tools are missing. */
  sampleQuery: string;
  demoUrl?: string;
}

const DEMOS_BASE = "https://ioc-project.github.io/cognition-protocols/demos";

const ON_DEMAND: DraftTrigger = { mode: "on_demand", cadence: "daily", time: "09:00", timezone: "UTC" };

const TIME_SLOT: BlueprintSlot = {
  id: "time",
  label: "Time",
  options: [
    { value: "07:00", label: "7:00 AM" },
    { value: "09:00", label: "9:00 AM" },
    { value: "17:00", label: "5:00 PM" },
  ],
};

const TIMEZONE_SLOT: BlueprintSlot = {
  id: "timezone",
  label: "Time zone",
  options: [
    { value: "America/Los_Angeles", label: "Pacific" },
    { value: "America/New_York", label: "Eastern" },
    { value: "Europe/London", label: "UK" },
    { value: "Asia/Singapore", label: "Singapore" },
  ],
};

const MERAKI_DEVICES: CapabilityNeed = {
  label: "Meraki device inventory and configuration",
  kind: "tool",
  names: ["meraki-get-organization-devices", "meraki-devices", "getOrganizationDevices"],
};
const MERAKI_ALERTS: CapabilityNeed = {
  label: "Meraki alerts and device health",
  kind: "tool",
  names: ["meraki-get-network-alerts", "meraki-alerts", "getNetworkHealthAlerts"],
};
const SEND_REPORT: CapabilityNeed = {
  label: "Send a report (message or email)",
  kind: "tool",
  names: ["webex-send-message", "send-email", "send-message"],
};
const TICKETS: CapabilityNeed = {
  label: "Read and update tickets",
  kind: "tool",
  names: ["servicenow-incidents", "jira-search", "tickets"],
};
const MEMORY: CapabilityNeed = { label: "Search stored evidence", kind: "tool", names: ["memory-search"] };
const WEB: CapabilityNeed = { label: "Search the web", kind: "tool", names: ["web-search"] };
const GRAPH: CapabilityNeed = { label: "Query the knowledge graph", kind: "tool", names: ["query_graph_database"] };
const CALC: CapabilityNeed = { label: "Calculate", kind: "tool", names: ["calc"] };
const FORMAT: CapabilityNeed = { label: "Format answers", kind: "skill", names: ["answer-formatting"] };

export const BLUEPRINTS: Blueprint[] = [
  {
    id: "compliance-monitoring",
    kind: "agent",
    title: "Compliance monitoring",
    prompt:
      "Build a Meraki compliance monitoring agent that checks device configuration against policy, flags drift, and sends a concise report every day at {time} {timezone}.",
    name: "meraki-compliance-monitor",
    description: "Checks Meraki device configuration against policy and reports drift daily.",
    intent:
      "Every day at {time} {timezone}, check Meraki device configuration against the compliance policy and send a concise drift report.",
    slots: [TIME_SLOT, TIMEZONE_SLOT],
    agents: [
      {
        id: "compliance-monitor",
        role: "coordinator",
        description: "Meraki compliance monitor.",
        instructions:
          "You monitor Meraki networks for compliance drift. Read the device inventory and configuration, compare each setting with the policy, and list every deviation with the device, the setting, the expected value and the observed value. Rank deviations by risk. Send one concise report; do not change any configuration.",
        temperature: 0.2,
        needs: [MERAKI_DEVICES, MERAKI_ALERTS, SEND_REPORT, FORMAT],
      },
    ],
    protocol: "none",
    governance: "hitl",
    trigger: { mode: "schedule", cadence: "daily", time: "09:00", timezone: "America/Los_Angeles" },
    sampleQuery:
      "Policy: SSIDs must use WPA3, switch ports must not be in trunk mode unless tagged uplink, firmware must be on the latest stable train. Observed today: MR46 'lobby-ap' uses WPA2-PSK; MS225 'floor2-sw' port 14 is trunk with no uplink tag; MX68 'branch-fw' firmware is two releases behind. Write the daily drift report.",
  },
  {
    id: "compliance-auditor",
    kind: "agent",
    title: "Compliance auditor",
    prompt:
      "Build a compliance auditor that reviews {framework} controls against the collected evidence and writes a findings report with gaps and remediation steps.",
    name: "compliance-auditor",
    description: "Reviews controls against evidence and reports gaps with remediation.",
    intent: "Review {framework} controls against the collected evidence and report gaps with remediation steps.",
    slots: [
      {
        id: "framework",
        label: "Framework",
        options: [
          { value: "SOC 2", label: "SOC 2" },
          { value: "HIPAA", label: "HIPAA" },
          { value: "ISO 27001", label: "ISO 27001" },
        ],
      },
    ],
    agents: [
      {
        id: "compliance-auditor",
        role: "coordinator",
        description: "Compliance auditor.",
        instructions:
          "You audit {framework} controls. For each control, find the supporting evidence, state whether it is met, partially met or not met, and cite the evidence you used. For every gap, give a concrete remediation step and an owner role. Never mark a control as met without evidence.",
        temperature: 0.1,
        needs: [MEMORY, GRAPH, FORMAT],
      },
    ],
    protocol: "none",
    governance: "hardened",
    trigger: ON_DEMAND,
    sampleQuery:
      "Audit these {framework} controls. Access reviews: evidence shows quarterly reviews for Q1 and Q2 only. Encryption at rest: evidence shows AES-256 on all databases. Incident response: a written plan exists but no test in the last 12 months. Report each control's status, the evidence used, and remediation for gaps.",
  },
  {
    id: "ticket-triage",
    kind: "agent",
    title: "Ticket triage",
    prompt:
      "Build a ticket triage agent that reads new {queue} tickets, classifies severity, suggests an owner, and drafts a first reply.",
    name: "ticket-triage",
    description: "Classifies new tickets, suggests an owner and drafts a first reply.",
    intent: "Triage new {queue} tickets: classify severity, suggest an owner and draft a first reply.",
    slots: [
      {
        id: "queue",
        label: "Queue",
        options: [
          { value: "IT service desk", label: "IT service desk" },
          { value: "network operations", label: "Network operations" },
          { value: "security operations", label: "Security operations" },
        ],
      },
    ],
    agents: [
      {
        id: "ticket-triage",
        role: "coordinator",
        description: "Ticket triage agent.",
        instructions:
          "You triage {queue} tickets. For each new ticket, classify severity (P1 to P4) with a one-line reason, suggest the owning team, and draft a short first reply to the requester. Flag anything that looks like a security incident as P1. Draft replies only; do not close or reassign tickets.",
        temperature: 0.3,
        needs: [TICKETS, MEMORY, WEB],
      },
    ],
    protocol: "none",
    governance: "hitl",
    trigger: ON_DEMAND,
    sampleQuery:
      "New ticket: \"Since this morning about 40 users on the third floor cannot reach the VPN; the rest of the office is fine. Several users also got a pop-up asking them to re-enter their password on an unfamiliar page.\" Triage it.",
  },
  {
    id: "incident-war-room",
    kind: "app",
    title: "Incident war room",
    prompt:
      "Build an incident war room app where specialists investigate a {service} outage in parallel and agree on the root cause before reporting.",
    name: "incident-war-room",
    description: "Specialists investigate an outage in parallel and agree on the root cause.",
    intent: "Investigate a {service} outage with several specialists and report one agreed root cause.",
    slots: [
      {
        id: "service",
        label: "Service",
        options: [
          { value: "WAN", label: "WAN" },
          { value: "data center", label: "Data center" },
          { value: "SaaS application", label: "SaaS application" },
        ],
      },
    ],
    agents: [
      {
        id: "incident-commander",
        role: "coordinator",
        description: "Incident commander.",
        instructions:
          "You run the war room for a {service} outage. Brief each specialist, collect their findings, and drive them to one agreed root cause and next action. Report the timeline, the root cause, the evidence and the open risks.",
        temperature: 0.2,
        needs: [FORMAT],
      },
      {
        id: "log-analyst",
        role: "specialist",
        description: "Log and telemetry analyst.",
        instructions: "You read logs and telemetry for the affected {service} and report anomalies with timestamps.",
        needs: [MEMORY],
      },
      {
        id: "network-analyst",
        role: "specialist",
        description: "Network path analyst.",
        instructions: "You check the network path to the affected {service} and report loss, latency and routing changes.",
        needs: [GRAPH],
      },
      {
        id: "change-reviewer",
        role: "specialist",
        description: "Recent change reviewer.",
        instructions: "You review recent changes near the {service} and say which could explain the outage.",
        needs: [WEB],
      },
    ],
    protocol: "accord",
    governance: "hardened",
    trigger: ON_DEMAND,
    sampleQuery:
      "The {service} has been degraded since 14:05 UTC: p95 latency rose from 80 ms to 900 ms and 3% of requests fail. A routing policy change was pushed at 13:58 UTC. Logs show TCP retransmits spiking on the east edge routers. Find the agreed root cause and next action.",
    demoUrl: `${DEMOS_BASE}/sre-triage/`,
  },
  {
    id: "change-review-board",
    kind: "app",
    title: "Change review board",
    prompt:
      "Build a change review board app where reviewers assess proposed {change} changes and reach consensus to approve, approve with conditions, or reject.",
    name: "change-review-board",
    description: "Reviewers assess a proposed change and reach a consensus decision.",
    intent: "Assess a proposed {change} change and reach a consensus decision with conditions.",
    slots: [
      {
        id: "change",
        label: "Change type",
        options: [
          { value: "firewall", label: "Firewall" },
          { value: "routing", label: "Routing" },
          { value: "identity policy", label: "Identity policy" },
        ],
      },
    ],
    agents: [
      {
        id: "change-manager",
        role: "coordinator",
        description: "Change manager.",
        instructions:
          "You chair the review of a proposed {change} change. Ask each reviewer for a position, reconcile their concerns, and record the decision with its conditions and rollback plan.",
        temperature: 0.2,
        needs: [FORMAT],
      },
      {
        id: "risk-reviewer",
        role: "specialist",
        description: "Operational risk reviewer.",
        instructions: "You assess the blast radius and rollback risk of the proposed {change} change.",
        needs: [GRAPH],
      },
      {
        id: "security-reviewer",
        role: "specialist",
        description: "Security reviewer.",
        instructions: "You assess whether the proposed {change} change weakens any security control.",
        needs: [WEB],
      },
    ],
    protocol: "concord",
    governance: "hitl",
    trigger: ON_DEMAND,
    sampleQuery:
      "Proposed {change} change: allow inbound TCP 8443 from any source to the new partner portal in the DMZ, effective tonight, with no rollback plan attached. Reach a decision with conditions.",
    demoUrl: `${DEMOS_BASE}/coding-architect-team/`,
  },
  {
    id: "renewal-desk",
    kind: "app",
    title: "Renewal desk",
    prompt:
      "Build a renewal desk app where pricing, usage and finance specialists agree on a renewal discount for {segment} customers.",
    name: "renewal-desk",
    description: "Specialists agree on a renewal discount backed by usage and margin.",
    intent: "Recommend one agreed renewal discount for a {segment} customer, with the reasoning behind it.",
    slots: [
      {
        id: "segment",
        label: "Segment",
        options: [
          { value: "enterprise", label: "Enterprise" },
          { value: "commercial", label: "Commercial" },
          { value: "public sector", label: "Public sector" },
        ],
      },
    ],
    agents: [
      {
        id: "account-lead",
        role: "coordinator",
        description: "Account lead.",
        instructions:
          "You lead the renewal for a {segment} customer. Collect the specialists' views and converge on one discount with its justification and conditions.",
        temperature: 0.3,
        needs: [FORMAT],
      },
      {
        id: "pricing-analyst",
        role: "specialist",
        description: "Pricing analyst.",
        instructions: "You propose a discount range for {segment} renewals from list price and past deals.",
        needs: [CALC],
      },
      {
        id: "usage-analyst",
        role: "specialist",
        description: "Usage analyst.",
        instructions: "You summarise the customer's product usage and adoption trend.",
        needs: [MEMORY],
      },
      {
        id: "finance-reviewer",
        role: "specialist",
        description: "Finance reviewer.",
        instructions: "You check that the proposed discount keeps the deal above the margin floor.",
        needs: [CALC],
      },
    ],
    protocol: "accord",
    governance: "hardened",
    trigger: ON_DEMAND,
    sampleQuery:
      "Renewal for a {segment} customer: list price 500k per year, they asked for 25% off. Usage grew 30% year over year with 85% seat adoption. Margin floor is 60%; at list price margin is 78%. Agree on a discount.",
    demoUrl: `${DEMOS_BASE}/customer-renewal-discount/`,
  },
];

export function blueprintsFor(kind: FlowKind): Blueprint[] {
  return BLUEPRINTS.filter((bp) => bp.kind === kind);
}

export function blueprintById(id: string | null | undefined): Blueprint | undefined {
  return BLUEPRINTS.find((bp) => bp.id === id);
}

export function defaultSlotValues(bp: Blueprint): Record<string, string> {
  const values: Record<string, string> = {};
  for (const slot of bp.slots) {
    const preset =
      slot.id === "time" ? bp.trigger.time : slot.id === "timezone" ? bp.trigger.timezone : undefined;
    values[slot.id] = slot.options.find((o) => o.value === preset)?.value ?? slot.options[0]?.value ?? "";
  }
  return values;
}

/** Fill `{slot}` tokens with the slot's display label. */
export function fillTemplate(text: string, bp: Blueprint, values: Record<string, string>): string {
  return text.replace(/\{(\w+)\}/g, (match, id: string) => {
    const slot = bp.slots.find((s) => s.id === id);
    if (!slot) return match;
    const value = values[id];
    return slot.options.find((o) => o.value === value)?.label ?? value ?? match;
  });
}

export function draftFromBlueprint(
  bp: Blueprint,
  values: Record<string, string>,
  defaultModel: string,
): SpecDraft {
  const fill = (text: string) => fillTemplate(text, bp, values);
  const trigger: DraftTrigger =
    bp.trigger.mode === "schedule"
      ? {
          ...bp.trigger,
          time: values.time ?? bp.trigger.time,
          timezone: values.timezone ?? bp.trigger.timezone,
        }
      : { ...bp.trigger };
  return {
    kind: bp.kind,
    blueprintId: bp.id,
    prompt: fill(bp.prompt),
    name: bp.name,
    description: fill(bp.description),
    intent: fill(bp.intent),
    agents: bp.agents.map((agent) => ({
      id: agent.id,
      role: agent.role,
      description: fill(agent.description),
      instructions: fill(agent.instructions),
      model: defaultModel,
      temperature: agent.temperature ?? 0.3,
      tools: [],
      skills: [],
      needs: agent.needs.map((need) => ({ ...need, names: [...need.names] })),
    })),
    protocol: bp.protocol,
    governance: bp.governance,
    trigger,
    sampleQuery: fill(bp.sampleQuery),
  };
}
