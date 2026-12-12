//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0

/**
 * Parsing and helpers for AIR catalogs — the `application/ai-catalog+json`
 * skill-registry index used by hosts such as the IoC Cognition Protocols
 * (ACCORD / CONCORD). A catalog lists skill releases (one entry per version);
 * the UI groups them by identifier, lets the user pick a version, and emits a
 * `spec.skills` snippet so an agent can be built "the IoC way".
 */

/** Media type of an AIR catalog document. */
export const AIR_CATALOG_MEDIA_TYPE = "application/ai-catalog+json";

/** The host that publishes a catalog. */
export interface AirHost {
  displayName: string;
  identifier: string;
  documentationUrl?: string;
}

/** A single catalog entry: one release of one skill. */
export interface AirEntry {
  /** Stable urn identifying the skill (shared across versions). */
  identifier: string;
  /** Human / folder name of the skill, e.g. "accord-initiator". */
  displayName: string;
  version: string;
  /** Payload media type, e.g. "application/agent-skills+zip". */
  type: string;
  description: string;
  tags: string[];
  /** Download / release URL for this version. */
  url: string;
  /** ISO-8601 timestamp of the release. */
  updatedAt: string;
}

export interface AirCatalog {
  specVersion: string;
  host: AirHost;
  entries: AirEntry[];
}

/** Thrown when an input does not conform to the AIR catalog shape. */
export class AirCatalogParseError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "AirCatalogParseError";
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function str(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function parseHost(raw: unknown): AirHost {
  if (!isRecord(raw)) {
    throw new AirCatalogParseError("catalog `host` must be an object");
  }
  return {
    displayName: str(raw.displayName) || str(raw.identifier) || "Unknown host",
    identifier: str(raw.identifier),
    documentationUrl: str(raw.documentationUrl) || undefined,
  };
}

function parseEntry(raw: unknown, index: number): AirEntry {
  if (!isRecord(raw)) {
    throw new AirCatalogParseError(`entry at index ${index} must be an object`);
  }
  const identifier = str(raw.identifier);
  const displayName = str(raw.displayName) || identifier;
  if (!identifier && !displayName) {
    throw new AirCatalogParseError(
      `entry at index ${index} is missing both \`identifier\` and \`displayName\``,
    );
  }
  const tags = Array.isArray(raw.tags)
    ? raw.tags.filter((t): t is string => typeof t === "string")
    : [];
  return {
    identifier: identifier || displayName,
    displayName,
    version: str(raw.version) || "0.0.0",
    type: str(raw.type),
    description: str(raw.description),
    tags,
    url: str(raw.url),
    updatedAt: str(raw.updatedAt),
  };
}

/**
 * Parse and validate an AIR catalog. Accepts either a parsed object or a raw
 * JSON string. Unknown-but-well-formed documents are tolerated (optional
 * fields default); structurally invalid documents throw AirCatalogParseError.
 */
export function parseAirCatalog(input: unknown): AirCatalog {
  let doc: unknown = input;
  if (typeof input === "string") {
    try {
      doc = JSON.parse(input);
    } catch (err) {
      throw new AirCatalogParseError(
        `not valid JSON: ${(err as Error).message}`,
      );
    }
  }
  if (!isRecord(doc)) {
    throw new AirCatalogParseError("catalog must be a JSON object");
  }
  if (!Array.isArray(doc.entries)) {
    throw new AirCatalogParseError("catalog `entries` must be an array");
  }
  return {
    specVersion: str(doc.specVersion) || "1.0",
    host: parseHost(doc.host),
    entries: doc.entries.map(parseEntry),
  };
}

/**
 * Compare two dotted version strings numerically (semver-ish). Non-numeric
 * segments fall back to a locale string compare. Returns <0, 0, or >0.
 *
 * @example compareVersions("0.2.0", "0.10.0") // < 0
 */
export function compareVersions(a: string, b: string): number {
  const pa = a.split(".");
  const pb = b.split(".");
  const len = Math.max(pa.length, pb.length);
  for (let i = 0; i < len; i++) {
    const sa = pa[i] ?? "0";
    const sb = pb[i] ?? "0";
    const na = Number(sa);
    const nb = Number(sb);
    if (Number.isFinite(na) && Number.isFinite(nb)) {
      if (na !== nb) return na - nb;
    } else {
      const cmp = sa.localeCompare(sb);
      if (cmp !== 0) return cmp;
    }
  }
  return 0;
}

/** All releases of one skill, newest first. */
export interface AirEntryGroup {
  identifier: string;
  displayName: string;
  /** Highest-version release (ties broken by `updatedAt`). */
  latest: AirEntry;
  /** Every release, sorted newest version first. */
  versions: AirEntry[];
}

/**
 * Collapse per-version entries into one group per `identifier`, each exposing
 * its full version list (newest first) and the latest release. Groups are
 * returned sorted by display name.
 */
export function groupEntriesByIdentifier(entries: AirEntry[]): AirEntryGroup[] {
  const byId = new Map<string, AirEntry[]>();
  for (const entry of entries) {
    const list = byId.get(entry.identifier);
    if (list) list.push(entry);
    else byId.set(entry.identifier, [entry]);
  }

  const groups: AirEntryGroup[] = [];
  for (const [identifier, list] of byId) {
    const versions = [...list].sort((a, b) => {
      const byVersion = compareVersions(b.version, a.version);
      if (byVersion !== 0) return byVersion;
      return (b.updatedAt ?? "").localeCompare(a.updatedAt ?? "");
    });
    groups.push({
      identifier,
      displayName: versions[0].displayName,
      latest: versions[0],
      versions,
    });
  }

  return groups.sort((a, b) => a.displayName.localeCompare(b.displayName));
}

export type ProtocolFamily = "ACCORD" | "CONCORD" | "Other";
export type ProtocolRole = "initiator" | "receiver" | undefined;

/** Best-effort protocol family from a skill's name/identifier. */
export function protocolFamily(entry: {
  displayName: string;
  identifier: string;
}): ProtocolFamily {
  const hay = `${entry.displayName} ${entry.identifier}`.toLowerCase();
  if (hay.includes("accord")) return "ACCORD";
  if (hay.includes("concord")) return "CONCORD";
  return "Other";
}

/** Best-effort initiator/receiver role from a skill's name/identifier. */
export function protocolRole(entry: {
  displayName: string;
  identifier: string;
}): ProtocolRole {
  const hay = `${entry.displayName} ${entry.identifier}`.toLowerCase();
  if (hay.includes("initiator")) return "initiator";
  if (hay.includes("receiver")) return "receiver";
  return undefined;
}

/**
 * mas-lab consumes these skills by folder name: the skill's `displayName` is
 * the folder dropped into an agent's `skills/` dir and the string listed in
 * `spec.skills`. Returns the sorted, de-duplicated list of skill names.
 */
export function skillNamesFromEntries(entries: AirEntry[]): string[] {
  return Array.from(new Set(entries.map((e) => e.displayName))).sort((a, b) =>
    a.localeCompare(b),
  );
}
