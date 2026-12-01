//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0

/**
 * Builders that turn a selection of Cognition Protocol skills into mas-lab
 * manifests — the concrete artifacts for building agents "the IoC way".
 *
 * Two shapes are produced:
 *  - a single Agent manifest listing the skills in `spec.skills`;
 *  - an L9 insertion Overlay (Section 6 of the extended study) that adds the
 *    initiator skill to the coordinator and the receiver skill to each
 *    specialist, without touching the application.
 */
import { stringify } from "yaml";

const API_VERSION = "mas/v1";

/** A minimal Agent manifest that loads the given protocol skills. */
export function buildAgentSkillsManifest(
  agentName: string,
  skills: string[],
): string {
  const name = agentName.trim() || "my-agent";
  const manifest: Record<string, unknown> = {
    apiVersion: API_VERSION,
    kind: "Agent",
    metadata: { name },
    spec: {
      skills: dedupe(skills),
    },
  };
  return stringify(manifest);
}

export interface IocOverlayOptions {
  /** Overlay name, e.g. "concord". */
  name: string;
  /** Human description of what the overlay inserts. */
  description?: string;
  /** Coordinator / orchestrator agent id (gets the initiator skills). */
  coordinator: string;
  /** Specialist agent ids (each gets the receiver skills). */
  specialists: string[];
  /** Initiator skill folder names, e.g. ["concord-initiator"]. */
  initiatorSkills: string[];
  /** Receiver skill folder names, e.g. ["concord-receiver"]. */
  receiverSkills: string[];
}

/**
 * Build an L9 insertion overlay (targets the MAS) that adds the initiator
 * skills to the coordinator and the receiver skills to each specialist using
 * the additive `$op.add` patch form, so existing skills are preserved.
 */
export function buildIocOverlay(opts: IocOverlayOptions): string {
  const coordinator = opts.coordinator.trim();
  const specialists = dedupe(opts.specialists.map((s) => s.trim())).filter(
    (s) => s && s !== coordinator,
  );
  const initiatorSkills = dedupe(opts.initiatorSkills);
  const receiverSkills = dedupe(opts.receiverSkills);

  const agents: Record<string, unknown> = {};
  if (coordinator && initiatorSkills.length > 0) {
    agents[coordinator] = { skills: addOp(initiatorSkills) };
  }
  for (const specialist of specialists) {
    if (receiverSkills.length > 0) {
      agents[specialist] = { skills: addOp(receiverSkills) };
    }
  }

  const metadata: Record<string, unknown> = { name: opts.name.trim() || "l9" };
  if (opts.description?.trim()) metadata.description = opts.description.trim();

  const manifest: Record<string, unknown> = {
    apiVersion: API_VERSION,
    kind: "Overlay",
    metadata,
    spec: {
      target: { kind: "MAS" },
      patch: { agents },
    },
  };
  return stringify(manifest);
}

function addOp(values: string[]): { $op: { add: string[] } } {
  return { $op: { add: dedupe(values) } };
}

function dedupe(values: string[]): string[] {
  return Array.from(new Set(values.filter(Boolean)));
}
