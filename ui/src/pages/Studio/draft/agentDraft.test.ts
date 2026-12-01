//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";
import { parse } from "yaml";

import {
  buildAgentManifest,
  buildMasManifest,
  cronFor,
  draftIssues,
  generateYamlMap,
  matchRef,
  resolvedCapabilities,
  slugId,
  unresolvedNeeds,
  type Available,
  type SpecDraft,
} from "./agentDraft";
import {
  BLUEPRINTS,
  blueprintById,
  blueprintsFor,
  defaultSlotValues,
  draftFromBlueprint,
  fillTemplate,
} from "./blueprints";

const AVAILABLE: Available = {
  tools: [
    "library-samples:memory-search",
    "samples:memory-search",
    "library-samples:web-search",
    "library-samples:calc",
    "library-samples:query_graph_database",
    "library-skills:run-skill-script",
    "library-skills:skill-access",
  ],
  skills: ["library-samples:answer-formatting", "accord-initiator", "accord-receiver"],
};

function draftFor(id: string, values?: Record<string, string>): SpecDraft {
  const bp = blueprintById(id)!;
  return draftFromBlueprint(bp, values ?? defaultSlotValues(bp), "model-a");
}

describe("blueprints", () => {
  it("have unique ids and kebab-case names and agent ids", () => {
    const ids = BLUEPRINTS.map((bp) => bp.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const bp of BLUEPRINTS) {
      expect(bp.name).toBe(slugId(bp.name));
      for (const agent of bp.agents) expect(agent.id).toBe(slugId(agent.id));
    }
  });

  it("only use slots they declare", () => {
    for (const bp of BLUEPRINTS) {
      const declared = new Set(bp.slots.map((s) => s.id));
      const texts = [bp.prompt, bp.intent, bp.description, bp.sampleQuery, ...bp.agents.map((a) => a.instructions)];
      for (const text of texts) {
        for (const [, token] of text.matchAll(/\{(\w+)\}/g)) expect(declared.has(token)).toBe(true);
      }
    }
  });

  it("offer three quick starts per flow", () => {
    expect(blueprintsFor("agent")).toHaveLength(3);
    expect(blueprintsFor("app")).toHaveLength(3);
  });

  it("app blueprints have exactly one coordinator", () => {
    for (const bp of blueprintsFor("app")) {
      expect(bp.agents.filter((a) => a.role === "coordinator")).toHaveLength(1);
    }
  });

  it("fill slots with their labels", () => {
    const bp = blueprintById("compliance-monitoring")!;
    const text = fillTemplate(bp.prompt, bp, { time: "09:00", timezone: "America/Los_Angeles" });
    expect(text).toContain("every day at 9:00 AM Pacific.");
    expect(text).not.toContain("{");
  });
});

describe("draftFromBlueprint", () => {
  it("carries slot values into the schedule", () => {
    const draft = draftFor("compliance-monitoring", { time: "17:00", timezone: "Europe/London" });
    expect(draft.trigger).toMatchObject({ mode: "schedule", time: "17:00", timezone: "Europe/London" });
    expect(draft.agents[0].model).toBe("model-a");
  });
});

describe("capability resolution", () => {
  it("matches refs by name part, first match wins", () => {
    expect(matchRef(AVAILABLE.tools, ["memory-search"])).toBe("library-samples:memory-search");
    expect(matchRef(AVAILABLE.tools, ["nope", "calc"])).toBe("library-samples:calc");
    expect(matchRef(AVAILABLE.tools, ["nope"])).toBeUndefined();
  });

  it("adds protocol skills and script tools to the coordinator", () => {
    const draft = draftFor("incident-war-room");
    const lead = draft.agents.find((a) => a.role === "coordinator")!;
    const caps = resolvedCapabilities(draft, lead, AVAILABLE);
    expect(caps.skills).toContain("accord-initiator");
    expect(caps.tools).toEqual(
      expect.arrayContaining(["library-skills:run-skill-script", "library-skills:skill-access"]),
    );
    const specialist = draft.agents.find((a) => a.role === "specialist")!;
    expect(resolvedCapabilities(draft, specialist, AVAILABLE).skills).toContain("accord-receiver");
  });

  it("reports needs the scope cannot satisfy instead of inventing refs", () => {
    const draft = draftFor("compliance-monitoring");
    const missing = unresolvedNeeds(draft, AVAILABLE).map((u) => u.need.label);
    expect(missing).toContain("Meraki alerts and device health");
    const manifest = buildAgentManifest(draft, draft.agents[0], AVAILABLE);
    const tools = ((manifest.spec as Record<string, unknown>).tools as string[] | undefined) ?? [];
    expect(tools.some((t) => t.includes("meraki"))).toBe(false);
  });
});

describe("manifests", () => {
  it("builds a MAS whose coordinator delegates to every specialist", () => {
    const draft = draftFor("renewal-desk");
    const mas = buildMasManifest(draft) as {
      kind: string;
      spec: { agency: { agents: { id: string; ref: string }[] }; workflow: { entry: string; nodes: { id: string; delegates_to?: string[] }[] } };
      "x-studio": Record<string, unknown>;
    };
    expect(mas.kind).toBe("MAS");
    expect(mas.spec.workflow.entry).toBe("account-lead");
    expect(mas.spec.agency.agents.map((a) => a.ref)).toContain("pricing-analyst.agent");
    const lead = mas.spec.workflow.nodes.find((n) => n.id === "account-lead")!;
    expect(lead.delegates_to).toEqual(["pricing-analyst", "usage-analyst", "finance-reviewer"]);
    expect(mas["x-studio"]).toMatchObject({ blueprint: "renewal-desk", protocol: "accord", controls: ["with-hardened"] });
  });

  it("wraps a single agent in a one-node MAS and records the schedule", () => {
    const draft = draftFor("compliance-monitoring");
    const map = generateYamlMap(draft, AVAILABLE);
    expect(Object.keys(map).sort()).toEqual(["agent:compliance-monitor", "mas"]);
    const mas = parse(map.mas);
    expect(mas.spec.workflow.nodes).toEqual([{ id: "compliance-monitor", role: "coordinator" }]);
    expect(mas["x-studio"].trigger).toEqual({ mode: "schedule", cron: "0 9 * * *", timezone: "America/Los_Angeles" });
    const agent = parse(map["agent:compliance-monitor"]);
    expect(agent.spec.description).toBeTruthy();
    expect(agent.spec.models).toEqual([{ id: "main", model: "model-a", temperature: 0.2 }]);
    expect(agent.spec.context.intent).toContain("9:00 AM Pacific");
  });

  it("turns cadences into cron", () => {
    const base = { mode: "schedule" as const, timezone: "UTC", time: "07:30" };
    expect(cronFor({ ...base, cadence: "daily" })).toBe("30 7 * * *");
    expect(cronFor({ ...base, cadence: "weekdays" })).toBe("30 7 * * 1-5");
    expect(cronFor({ ...base, cadence: "hourly" })).toBe("30 * * * *");
  });
});

describe("draftIssues", () => {
  it("is clean apart from warnings for a resolvable app", () => {
    const draft = draftFor("renewal-desk");
    expect(draftIssues(draft, AVAILABLE).filter((i) => i.severity === "error")).toEqual([]);
  });

  it("flags bad names, duplicate ids and missing coordinators", () => {
    const draft = draftFor("renewal-desk");
    draft.name = "Renewal Desk";
    draft.agents[1].id = draft.agents[2].id;
    draft.agents[0].role = "specialist";
    const messages = draftIssues(draft, AVAILABLE).map((i) => i.message);
    expect(messages).toContain("Use lowercase letters, digits and dashes in the name.");
    expect(messages).toContain("Agent ids must be unique.");
    expect(messages).toContain("An app needs exactly one coordinator.");
  });

  it("requires enough specialists for ACCORD", () => {
    const draft = draftFor("incident-war-room");
    draft.agents = draft.agents.slice(0, 2);
    const errors = draftIssues(draft, AVAILABLE).filter((i) => i.section === "collaboration" && i.severity === "error");
    expect(errors).toHaveLength(1);
  });
});
