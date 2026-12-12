//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0

/**
 * Static knowledge of the two L9 Cognition Protocols, distilled from
 * "Agreeing on Purpose, Deciding Under Conflict" (extended version),
 * Outshift by Cisco, October 2026. Used to render protocol context in the
 * Cognition Protocols studio page so agents can be built "the IoC way".
 */
import type { ProtocolFamily } from "@/api/airCatalog";

export interface ProtocolPhase {
  /** Phase label, e.g. "CONVENE" or "REPAIR". */
  name: string;
  /** One-line description of what the phase does. */
  summary: string;
}

export interface ProtocolControl {
  symbol: string;
  name: string;
  /** Which construction guarantee this control buys. */
  buys: string;
  description: string;
}

export interface ProtocolGuarantee {
  name: string;
  statement: string;
}

export interface ProtocolInfo {
  family: Exclude<ProtocolFamily, "Other">;
  title: string;
  tagline: string;
  /** When the protocol runs relative to the task. */
  timing: string;
  summary: string;
  /** The skill folder name an orchestrator/coordinator loads. */
  initiatorSkill: string;
  /** The skill folder name a specialist/participant loads. */
  receiverSkill: string;
  phases: ProtocolPhase[];
  guarantees: ProtocolGuarantee[];
  controls?: ProtocolControl[];
  /** Measured headline results, as reported in the extended study. */
  evaluation: string[];
  accent: ProtocolFamily;
}

export const ACCORD: ProtocolInfo = {
  family: "ACCORD",
  title: "ACCORD",
  tagline: "Intent alignment — establishing shared intent before work begins",
  timing: "Runs once, before the first delegation.",
  summary:
    "Each agent broadcasts what it holds — who it is, what the task is, what terms mean, who knows what, and how 'done' is checked. ACCORD folds those contributions into one shared Intent Contract by coverage, not negotiation: conflicts are recorded and flagged rather than resolved.",
  initiatorSkill: "accord-initiator",
  receiverSkill: "accord-receiver",
  phases: [
    { name: "CONVENE", summary: "Participants and capabilities → a merged roster." },
    { name: "FRAME", summary: "The task, restated and merged with support counts." },
    { name: "GROUND", summary: "Terminology linked or split into distinct senses." },
    { name: "VERIFY", summary: "Who knows what, plus acceptance criteria per verifier." },
    { name: "LOCK", summary: "Quorum commit → the Intent Contract (CONCORD's precondition)." },
  ],
  guarantees: [
    {
      name: "Convergence",
      statement:
        "Merges only add, so the model grows monotonically over a finite space and reaches a fixed point. Gaps are reported, never invented.",
    },
    {
      name: "Benefit reporting",
      statement:
        "Per-agent uplift, coverage and surfaced defects are recorded at each phase barrier from the protocol's own counters.",
    },
    {
      name: "Bounded cost",
      statement:
        "Each phase stops when another round no longer buys enough coverage per token; group multicast keeps cost linear in the number of agents.",
    },
  ],
  evaluation: [
    "82.7% of runs lock a contract; failures occur early and cheaply.",
    "74.4% precision, 99.5% of locked terms used after the lock.",
    "Glossary uptake +17.9 pp; goal success flat vs. baseline (payoff still open).",
    "~379K prompt tokens/run, 86.5% cache-eligible.",
  ],
  accent: "ACCORD",
};

export const CONCORD: ProtocolInfo = {
  family: "CONCORD",
  title: "CONCORD",
  tagline: "Deciding under conflict — one outcome every agent can live with",
  timing: "Runs during the task, on the Intent Contract ACCORD locks.",
  summary:
    "Specialist agents reason correctly from different roles and disagree. CONCORD calibrates each agent's satisfaction onto one shared bar, grows candidate outcomes one at a time (authored by the least-satisfied agent), and commits the option whose worst-off agent is best off — issuing a certificate or naming the agent it could not satisfy and by how much.",
  initiatorSkill: "concord-initiator",
  receiverSkill: "concord-receiver",
  phases: [
    { name: "INITIALIZE", summary: "Two shared anchors rescale every agent's private scale." },
    { name: "PROPOSE + SCORE", summary: "One proposal per agent; every agent scores every proposal." },
    { name: "SELECT", summary: "Take the option whose worst-off agent is best off." },
    { name: "REPAIR", summary: "The least-satisfied agent writes the next option." },
    { name: "STOP", summary: "Commit when all clear the bar, or report who falls short." },
  ],
  guarantees: [
    {
      name: "Convergence",
      statement:
        "The leader is replaced only by a strict improvement for the worst-off agent over a finite pool, so the run cannot cycle and terminates within the round budget.",
    },
    {
      name: "Bounded cost",
      statement:
        "Rounds, candidates, evaluations and model calls are bounded before the run opens and reconciled against actual spend at the close.",
    },
    {
      name: "Certified benefit",
      statement:
        "A success proves every agent is at or above the floor — not a majority, not an average. Certifies agreement, not correctness.",
    },
  ],
  controls: [
    {
      symbol: "τ",
      name: "Satisfaction floor",
      buys: "Benefit",
      description: "The level below which an outcome is unacceptable to a role.",
    },
    {
      symbol: "ε",
      name: "Acceptance margin",
      buys: "Convergence",
      description: "Minimum improvement required to replace the standing answer.",
    },
    {
      symbol: "B",
      name: "Round budget",
      buys: "Cost",
      description: "Upper bound on the number of rounds.",
    },
  ],
  evaluation: [
    "Compliance 100% on two use cases, 88.9–95.7% on the others.",
    "99.4% of agents satisfied; 99.3% of scores consistent with their reasoning.",
    "No committed run finished below the floor across four decision types.",
    "~876K tokens/run, 78% served from cache, against a published ceiling.",
  ],
  accent: "CONCORD",
};

export const PROTOCOLS: ProtocolInfo[] = [ACCORD, CONCORD];

/** The ACCORD → CONCORD composition described in the extended study. */
export const HANDOFF_NOTE =
  "On INTENT-LOCKED, ACCORD hands CONCORD the Intent Contract — Roster, Frame, Glossary and Verifiable Objective — which are exactly CONCORD's preconditions. ACCORD establishes the accord; CONCORD reaches concord.";

/** Section 6: L9 inserts as an overlay — initiator on the coordinator, receiver on specialists. */
export const INSERTION_NOTE =
  "L9 inserts without a rewrite: an overlay adds the initiator skill to the coordinator and the receiver skill to each specialist. Nothing in the application changes, and the baseline stays runnable as the control arm.";

export function protocolInfoForFamily(
  family: ProtocolFamily,
): ProtocolInfo | undefined {
  return PROTOCOLS.find((p) => p.family === family);
}
