//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";

import {
  AirCatalogParseError,
  compareVersions,
  groupEntriesByIdentifier,
  parseAirCatalog,
  protocolFamily,
  protocolRole,
  skillNamesFromEntries,
  type AirEntry,
} from "./airCatalog";

const SAMPLE = {
  specVersion: "1.0",
  host: {
    displayName: "IoC Cognition Protocols",
    identifier: "urn:ioc-project:cognition-protocols",
    documentationUrl: "https://ioc-project.github.io/cognition-protocols/",
  },
  entries: [
    {
      identifier: "urn:air:ioc-project:skill:concord-receiver",
      displayName: "concord-receiver",
      version: "0.1.0",
      type: "application/agent-skills+zip",
      description: "old",
      tags: ["skill", "claude-code"],
      url: "https://example.test/concord-receiver-v0.1.0.zip",
      updatedAt: "2026-10-23T14:36:31Z",
    },
    {
      identifier: "urn:air:ioc-project:skill:concord-receiver",
      displayName: "concord-receiver",
      version: "0.3.0",
      type: "application/agent-skills+zip",
      description: "new",
      tags: ["skill"],
      url: "https://example.test/concord-receiver-v0.3.0.zip",
      updatedAt: "2026-11-27T08:59:16Z",
    },
    {
      identifier: "urn:air:ioc-project:skill:accord-initiator",
      displayName: "accord-initiator",
      version: "0.1.2",
      type: "application/agent-skills+zip",
      description: "pre-delegation",
      tags: ["skill"],
      url: "https://example.test/accord-initiator-v0.1.2.zip",
      updatedAt: "2026-11-12T10:28:36Z",
    },
  ],
};

describe("parseAirCatalog", () => {
  it("parses a well-formed catalog object", () => {
    const catalog = parseAirCatalog(SAMPLE);
    expect(catalog.specVersion).toBe("1.0");
    expect(catalog.host.displayName).toBe("IoC Cognition Protocols");
    expect(catalog.entries).toHaveLength(3);
  });

  it("parses a catalog provided as a JSON string", () => {
    const catalog = parseAirCatalog(JSON.stringify(SAMPLE));
    expect(catalog.entries).toHaveLength(3);
  });

  it("defaults optional fields and drops non-string tags", () => {
    const catalog = parseAirCatalog({
      host: { identifier: "urn:x" },
      entries: [{ identifier: "urn:x:skill:a", tags: ["ok", 5, null] }],
    });
    expect(catalog.specVersion).toBe("1.0");
    expect(catalog.host.displayName).toBe("urn:x");
    expect(catalog.entries[0].displayName).toBe("urn:x:skill:a");
    expect(catalog.entries[0].version).toBe("0.0.0");
    expect(catalog.entries[0].tags).toEqual(["ok"]);
  });

  it("throws on invalid JSON", () => {
    expect(() => parseAirCatalog("{not json")).toThrow(AirCatalogParseError);
  });

  it("throws when entries is missing", () => {
    expect(() => parseAirCatalog({ host: {} })).toThrow(AirCatalogParseError);
  });
});

describe("compareVersions", () => {
  it("orders numeric segments numerically, not lexically", () => {
    expect(compareVersions("0.2.0", "0.10.0")).toBeLessThan(0);
    expect(compareVersions("0.3.0", "0.1.0")).toBeGreaterThan(0);
    expect(compareVersions("1.0.0", "1.0.0")).toBe(0);
  });
});

describe("groupEntriesByIdentifier", () => {
  it("collapses versions and picks the latest per identifier", () => {
    const groups = groupEntriesByIdentifier(parseAirCatalog(SAMPLE).entries);
    expect(groups.map((g) => g.displayName)).toEqual([
      "accord-initiator",
      "concord-receiver",
    ]);
    const concord = groups.find((g) => g.displayName === "concord-receiver")!;
    expect(concord.latest.version).toBe("0.3.0");
    expect(concord.versions.map((v) => v.version)).toEqual(["0.3.0", "0.1.0"]);
  });
});

describe("protocol classification", () => {
  const entry = (displayName: string, identifier = ""): AirEntry => ({
    identifier: identifier || `urn:x:skill:${displayName}`,
    displayName,
    version: "0.1.0",
    type: "",
    description: "",
    tags: [],
    url: "",
    updatedAt: "",
  });

  it("derives family and role from the skill name", () => {
    expect(protocolFamily(entry("accord-initiator"))).toBe("ACCORD");
    expect(protocolFamily(entry("concord-receiver"))).toBe("CONCORD");
    expect(protocolFamily(entry("something-else"))).toBe("Other");
    expect(protocolRole(entry("accord-initiator"))).toBe("initiator");
    expect(protocolRole(entry("concord-receiver"))).toBe("receiver");
    expect(protocolRole(entry("standalone"))).toBeUndefined();
  });
});

describe("skillNamesFromEntries", () => {
  it("returns sorted, de-duplicated skill folder names", () => {
    const names = skillNamesFromEntries(parseAirCatalog(SAMPLE).entries);
    expect(names).toEqual(["accord-initiator", "concord-receiver"]);
  });
});
