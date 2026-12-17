//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";
import { parse } from "yaml";

import { buildAgentSkillsManifest, buildIocOverlay } from "./iocManifests";

describe("buildAgentSkillsManifest", () => {
  it("emits an Agent manifest listing de-duplicated skills", () => {
    const yaml = buildAgentSkillsManifest("coordinator", [
      "accord-initiator",
      "concord-initiator",
      "accord-initiator",
    ]);
    const doc = parse(yaml);
    expect(doc).toMatchObject({
      apiVersion: "mas/v1",
      kind: "Agent",
      metadata: { name: "coordinator" },
      spec: { skills: ["accord-initiator", "concord-initiator"] },
    });
  });

  it("falls back to a default agent name when blank", () => {
    const doc = parse(buildAgentSkillsManifest("  ", ["accord-receiver"]));
    expect(doc.metadata.name).toBe("my-agent");
  });
});

describe("buildIocOverlay", () => {
  it("adds the initiator skill to the coordinator and receiver to specialists", () => {
    const yaml = buildIocOverlay({
      name: "concord",
      description: "Insert CONCORD",
      coordinator: "sre",
      specialists: ["telemetry", "backend", "db"],
      initiatorSkills: ["concord-initiator"],
      receiverSkills: ["concord-receiver"],
    });
    const doc = parse(yaml);
    expect(doc.kind).toBe("Overlay");
    expect(doc.metadata).toEqual({ name: "concord", description: "Insert CONCORD" });
    expect(doc.spec.target).toEqual({ kind: "MAS" });
    expect(doc.spec.patch.agents.sre.skills).toEqual({
      $op: { add: ["concord-initiator"] },
    });
    expect(doc.spec.patch.agents.telemetry.skills).toEqual({
      $op: { add: ["concord-receiver"] },
    });
    expect(Object.keys(doc.spec.patch.agents)).toEqual([
      "sre",
      "telemetry",
      "backend",
      "db",
    ]);
  });

  it("never lists the coordinator as a specialist and de-dupes", () => {
    const doc = parse(
      buildIocOverlay({
        name: "accord",
        coordinator: "sre",
        specialists: ["sre", "backend", "backend"],
        initiatorSkills: ["accord-initiator"],
        receiverSkills: ["accord-receiver"],
      }),
    );
    expect(Object.keys(doc.spec.patch.agents)).toEqual(["sre", "backend"]);
    expect(doc.spec.patch.agents.sre.skills.$op.add).toEqual([
      "accord-initiator",
    ]);
  });
});
