//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { useCallback, useMemo, useState } from "react";
import {
  Box,
  Button,
  Checkbox,
  Divider,
  GeneralSize,
  IconButton,
  InputField,
  Link,
  MenuItem,
  Spinner,
  Stack,
  Tag,
  Tooltip,
  Typography,
  useTheme,
} from "@open-ui-kit/core";
import { Alert, Collapse } from "@mui/material";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import ExpandLessIcon from "@mui/icons-material/ExpandLess";

import { PageWithTitle } from "@/components";
import { CodeBlock } from "@/components/CodeBlock/CodeBlock";
import { ciscoBlue, magenta, violet } from "@/components/CanvasBuilder/color-tokens";
import {
  groupEntriesByIdentifier,
  parseAirCatalog,
  protocolFamily,
  protocolRole,
  type AirCatalog,
  type AirEntry,
  type AirEntryGroup,
  type ProtocolFamily,
} from "@/api/airCatalog";
import { BUNDLED_CATALOG, DEFAULT_CATALOG_URL } from "./catalogData";
import {
  HANDOFF_NOTE,
  INSERTION_NOTE,
  PROTOCOLS,
  type ProtocolInfo,
} from "./protocolInfo";
import { buildAgentSkillsManifest, buildIocOverlay } from "./iocManifests";

const INITIAL_CATALOG = parseAirCatalog(BUNDLED_CATALOG);

const PANEL = {
  background: "rgba(22, 25, 40, 0.72)",
  border: "1px solid rgba(255, 255, 255, 0.08)",
  borderRadius: "14px",
  backdropFilter: "blur(10px)",
  padding: "20px",
} as const;

function familyAccent(family: ProtocolFamily): string {
  if (family === "ACCORD") return ciscoBlue[50];
  if (family === "CONCORD") return violet[40];
  return "#8a90a6";
}

const FAMILY_ORDER: Record<ProtocolFamily, number> = {
  ACCORD: 0,
  CONCORD: 1,
  Other: 2,
};

function AccentTag({
  label,
  color,
  outlined,
}: {
  label: string;
  color: string;
  outlined?: boolean;
}) {
  return (
    <Tag
      size={GeneralSize.Small}
      sx={{
        color,
        background: outlined ? "transparent" : `${color}22`,
        border: `1px solid ${outlined ? color : "transparent"}`,
      }}
    >
      {label}
    </Tag>
  );
}

function CopyButton({ text, title = "Copy" }: { text: string; title?: string }) {
  const [copied, setCopied] = useState(false);
  const onCopy = useCallback(() => {
    void navigator.clipboard?.writeText(text).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    });
  }, [text]);
  return (
    <Tooltip title={copied ? "Copied" : title}>
      <IconButton size="small" onClick={onCopy} sx={{ color: "#c7ccda" }}>
        <ContentCopyIcon fontSize="small" />
      </IconButton>
    </Tooltip>
  );
}

function ProtocolCard({ info }: { info: ProtocolInfo }) {
  const accent = familyAccent(info.accent);
  return (
    <Box sx={{ ...PANEL, borderTop: `3px solid ${accent}`, flex: 1, minWidth: 320 }}>
      <Stack direction="row" sx={{ alignItems: "baseline", gap: "10px" }}>
        <Typography variant="h5" sx={{ color: accent, fontWeight: 700 }}>
          {info.title}
        </Typography>
        <Typography variant="caption" sx={{ color: "#9aa0b4" }}>
          {info.timing}
        </Typography>
      </Stack>
      <Typography sx={{ color: "#d7dbe8", fontStyle: "italic", mt: "2px" }}>
        {info.tagline}
      </Typography>
      <Typography variant="body2" sx={{ color: "#aab0c4", mt: "10px", lineHeight: 1.6 }}>
        {info.summary}
      </Typography>

      <Typography variant="overline" sx={{ color: accent, mt: "16px", display: "block" }}>
        Phases
      </Typography>
      <Stack direction="row" sx={{ flexWrap: "wrap", gap: "6px", mt: "4px" }}>
        {info.phases.map((phase, i) => (
          <Tooltip key={phase.name} title={phase.summary} arrow>
            <span>
              <Tag
                size={GeneralSize.Small}
                sx={{
                  color: "#e6e9f2",
                  background: "rgba(255,255,255,0.06)",
                  border: `1px solid ${accent}55`,
                }}
              >
                {`${i + 1}. ${phase.name}`}
              </Tag>
            </span>
          </Tooltip>
        ))}
      </Stack>

      {info.controls && (
        <>
          <Typography variant="overline" sx={{ color: accent, mt: "16px", display: "block" }}>
            Runtime controls
          </Typography>
          <Stack sx={{ gap: "4px", mt: "4px" }}>
            {info.controls.map((control) => (
              <Typography key={control.symbol} variant="body2" sx={{ color: "#aab0c4" }}>
                <b style={{ color: "#e6e9f2" }}>
                  {control.symbol} · {control.name}
                </b>{" "}
                — {control.description}{" "}
                <span style={{ color: accent }}>(buys {control.buys})</span>
              </Typography>
            ))}
          </Stack>
        </>
      )}

      <Typography variant="overline" sx={{ color: accent, mt: "16px", display: "block" }}>
        Guarantees
      </Typography>
      <Stack sx={{ gap: "4px", mt: "4px" }}>
        {info.guarantees.map((guarantee) => (
          <Typography key={guarantee.name} variant="body2" sx={{ color: "#aab0c4" }}>
            <b style={{ color: "#e6e9f2" }}>{guarantee.name}.</b> {guarantee.statement}
          </Typography>
        ))}
      </Stack>

      <Typography variant="overline" sx={{ color: accent, mt: "16px", display: "block" }}>
        Measured (extended study)
      </Typography>
      <Stack component="ul" sx={{ m: 0, pl: "18px", gap: "2px" }}>
        {info.evaluation.map((line) => (
          <Typography key={line} component="li" variant="body2" sx={{ color: "#aab0c4" }}>
            {line}
          </Typography>
        ))}
      </Stack>

      <Stack direction="row" sx={{ gap: "6px", mt: "16px", flexWrap: "wrap" }}>
        <AccentTag label={`initiator · ${info.initiatorSkill}`} color={accent} outlined />
        <AccentTag label={`receiver · ${info.receiverSkill}`} color="#c7ccda" outlined />
      </Stack>
    </Box>
  );
}

function SkillGroupCard({
  group,
  selectedVersion,
  included,
  onVersionChange,
  onToggle,
}: {
  group: AirEntryGroup;
  selectedVersion: string;
  included: boolean;
  onVersionChange: (identifier: string, version: string) => void;
  onToggle: (identifier: string, next: boolean) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const entry: AirEntry =
    group.versions.find((v) => v.version === selectedVersion) ?? group.latest;
  const family = protocolFamily(entry);
  const role = protocolRole(entry);
  const accent = familyAccent(family);
  const truncate = entry.description.length > 220;
  const short = truncate && !expanded ? `${entry.description.slice(0, 220)}…` : entry.description;

  return (
    <Box
      sx={{
        ...PANEL,
        borderLeft: `3px solid ${accent}`,
        outline: included ? `1px solid ${accent}aa` : "none",
      }}
    >
      <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "flex-start", gap: "8px" }}>
        <Stack direction="row" sx={{ alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
          <Typography sx={{ color: "#f0f2f8", fontWeight: 600, fontFamily: "monospace" }}>
            {group.displayName}
          </Typography>
          {family !== "Other" && <AccentTag label={family} color={accent} />}
          {role && <AccentTag label={role} color="#c7ccda" />}
        </Stack>
        <Stack direction="row" sx={{ alignItems: "center", gap: "4px" }}>
          <Checkbox
            checked={included}
            onChange={(e) => onToggle(group.identifier, e.target.checked)}
            sx={{ color: accent, "&.Mui-checked": { color: accent } }}
          />
          <Typography variant="caption" sx={{ color: "#c7ccda" }}>
            Include
          </Typography>
        </Stack>
      </Stack>

      <Typography variant="caption" sx={{ color: "#8a90a6", fontFamily: "monospace" }}>
        {group.identifier}
      </Typography>

      <Typography variant="body2" sx={{ color: "#aab0c4", mt: "8px", lineHeight: 1.6 }}>
        {short}
      </Typography>
      {truncate && (
        <Typography
          variant="caption"
          onClick={() => setExpanded((prev) => !prev)}
          sx={{ color: accent, cursor: "pointer", display: "inline-flex", alignItems: "center", gap: "2px", mt: "2px" }}
        >
          {expanded ? "Less" : "More"}
          {expanded ? <ExpandLessIcon sx={{ fontSize: 16 }} /> : <ExpandMoreIcon sx={{ fontSize: 16 }} />}
        </Typography>
      )}

      <Stack direction="row" sx={{ alignItems: "center", gap: "12px", mt: "12px", flexWrap: "wrap" }}>
        <InputField
          select
          size="small"
          label="Version"
          value={entry.version}
          onChange={(e) => onVersionChange(group.identifier, e.target.value)}
          sx={{ minWidth: 150 }}
        >
          {group.versions.map((v) => (
            <MenuItem key={v.version} value={v.version}>
              {v.version}
              {v.version === group.latest.version ? " (latest)" : ""}
            </MenuItem>
          ))}
        </InputField>
        {entry.updatedAt && (
          <Typography variant="caption" sx={{ color: "#8a90a6" }}>
            updated {entry.updatedAt.slice(0, 10)}
          </Typography>
        )}
        {entry.url && (
          <Link
            href={entry.url}
            target="_blank"
            rel="noopener noreferrer"
            sx={{ color: accent, display: "inline-flex", alignItems: "center", gap: "3px", fontSize: "13px" }}
          >
            release <OpenInNewIcon sx={{ fontSize: 14 }} />
          </Link>
        )}
      </Stack>

      {entry.tags.length > 0 && (
        <Stack direction="row" sx={{ gap: "4px", mt: "10px", flexWrap: "wrap" }}>
          {entry.tags.map((tag) => (
            <AccentTag key={tag} label={tag} color="#9aa0b4" outlined />
          ))}
        </Stack>
      )}
    </Box>
  );
}

const Protocols = () => {
  const theme = useTheme();
  const [catalog, setCatalog] = useState<AirCatalog>(INITIAL_CATALOG);
  const [sourceLabel, setSourceLabel] = useState("bundled snapshot");
  const [urlInput, setUrlInput] = useState(DEFAULT_CATALOG_URL);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [selectedVersion, setSelectedVersion] = useState<Record<string, string>>({});
  const [included, setIncluded] = useState<Record<string, boolean>>({});

  const [buildMode, setBuildMode] = useState<"agent" | "overlay">("overlay");
  const [agentName, setAgentName] = useState("my-agent");
  const [overlayName, setOverlayName] = useState("l9-protocols");
  const [coordinator, setCoordinator] = useState("moderator");
  const [specialistsText, setSpecialistsText] = useState("");

  const groups = useMemo(() => groupEntriesByIdentifier(catalog.entries), [catalog]);

  const orderedGroups = useMemo(
    () =>
      [...groups].sort((a, b) => {
        const fa = FAMILY_ORDER[protocolFamily(a.latest)];
        const fb = FAMILY_ORDER[protocolFamily(b.latest)];
        if (fa !== fb) return fa - fb;
        return a.displayName.localeCompare(b.displayName);
      }),
    [groups],
  );

  const currentEntryFor = useCallback(
    (group: AirEntryGroup): AirEntry =>
      group.versions.find((v) => v.version === selectedVersion[group.identifier]) ??
      group.latest,
    [selectedVersion],
  );

  const selectedEntries = useMemo(
    () => orderedGroups.filter((g) => included[g.identifier]).map(currentEntryFor),
    [orderedGroups, included, currentEntryFor],
  );

  const selectedSkillNames = useMemo(
    () => Array.from(new Set(selectedEntries.map((e) => e.displayName))),
    [selectedEntries],
  );

  const initiatorSkills = useMemo(
    () =>
      Array.from(
        new Set(selectedEntries.filter((e) => protocolRole(e) === "initiator").map((e) => e.displayName)),
      ),
    [selectedEntries],
  );
  const receiverSkills = useMemo(
    () =>
      Array.from(
        new Set(selectedEntries.filter((e) => protocolRole(e) === "receiver").map((e) => e.displayName)),
      ),
    [selectedEntries],
  );

  const specialists = useMemo(
    () => specialistsText.split(/[\s,]+/).map((s) => s.trim()).filter(Boolean),
    [specialistsText],
  );

  const generatedYaml = useMemo(() => {
    if (selectedSkillNames.length === 0) return "";
    if (buildMode === "agent") {
      return buildAgentSkillsManifest(agentName, selectedSkillNames);
    }
    const families = Array.from(new Set(selectedEntries.map((e) => protocolFamily(e)))).filter(
      (f) => f !== "Other",
    );
    return buildIocOverlay({
      name: overlayName,
      description: `Insert ${families.join(" + ")} L9 cognition protocols as skills.`,
      coordinator,
      specialists,
      initiatorSkills,
      receiverSkills,
    });
  }, [
    buildMode,
    agentName,
    overlayName,
    coordinator,
    specialists,
    selectedSkillNames,
    selectedEntries,
    initiatorSkills,
    receiverSkills,
  ]);

  const handleLoadUrl = useCallback(async () => {
    const url = urlInput.trim();
    if (!url) return;
    setLoading(true);
    setLoadError(null);
    try {
      const res = await fetch(url, { headers: { Accept: "application/json" } });
      if (!res.ok) throw new Error(`HTTP ${res.status} ${res.statusText}`);
      const json = await res.json();
      const parsed = parseAirCatalog(json);
      setCatalog(parsed);
      setSourceLabel(url);
      setSelectedVersion({});
    } catch (err) {
      setLoadError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, [urlInput]);

  const handleResetBundled = useCallback(() => {
    setCatalog(INITIAL_CATALOG);
    setSourceLabel("bundled snapshot");
    setLoadError(null);
    setSelectedVersion({});
  }, []);

  const onVersionChange = useCallback((identifier: string, version: string) => {
    setSelectedVersion((prev) => ({ ...prev, [identifier]: version }));
  }, []);
  const onToggle = useCallback((identifier: string, next: boolean) => {
    setIncluded((prev) => ({ ...prev, [identifier]: next }));
  }, []);

  return (
    <PageWithTitle
      sx={{ background: "radial-gradient(1200px 600px at 20% -10%, #141a33 0%, #0c0e18 55%)" }}
      title={
        <Stack sx={{ gap: "4px" }}>
          <Typography variant="h5" sx={{ color: theme.palette.vars.interactivePrimaryDefaultDefault }}>
            Cognition Protocols
          </Typography>
          <Typography variant="body2" sx={{ color: "#9aa0b4" }}>
            Build agents the IoC way — add L9 ACCORD &amp; CONCORD skills from an
            AIR catalog, then generate the manifests to wire them in.
          </Typography>
          <Stack direction="row" sx={{ gap: "8px", alignItems: "center", mt: "4px", flexWrap: "wrap" }}>
            <AccentTag label={catalog.host.displayName} color="#e6e9f2" outlined />
            <Typography variant="caption" sx={{ color: "#8a90a6" }}>
              spec {catalog.specVersion} · {catalog.entries.length} releases · source: {sourceLabel}
            </Typography>
            {catalog.host.documentationUrl && (
              <Link
                href={catalog.host.documentationUrl}
                target="_blank"
                rel="noopener noreferrer"
                sx={{ color: ciscoBlue[50], display: "inline-flex", alignItems: "center", gap: "3px", fontSize: "12px" }}
              >
                docs <OpenInNewIcon sx={{ fontSize: 13 }} />
              </Link>
            )}
          </Stack>
        </Stack>
      }
    >
      <Stack sx={{ gap: "24px" }}>
        {/* Protocol knowledge */}
        <Stack direction="row" sx={{ gap: "16px", flexWrap: "wrap" }}>
          {PROTOCOLS.map((info) => (
            <ProtocolCard key={info.family} info={info} />
          ))}
        </Stack>
        <Box sx={{ ...PANEL, borderTop: `3px solid ${magenta[50]}` }}>
          <Typography variant="overline" sx={{ color: magenta[40] }}>
            Handoff &amp; insertion
          </Typography>
          <Typography variant="body2" sx={{ color: "#aab0c4", lineHeight: 1.6 }}>
            {HANDOFF_NOTE}
          </Typography>
          <Typography variant="body2" sx={{ color: "#aab0c4", lineHeight: 1.6, mt: "8px" }}>
            {INSERTION_NOTE}
          </Typography>
        </Box>

        {/* Catalog source */}
        <Box sx={PANEL}>
          <Typography variant="overline" sx={{ color: "#c7ccda" }}>
            Catalog source (application/ai-catalog+json)
          </Typography>
          <Stack direction="row" sx={{ gap: "8px", alignItems: "center", mt: "6px", flexWrap: "wrap" }}>
            <InputField
              size="small"
              label="Catalog URL"
              value={urlInput}
              onChange={(e) => setUrlInput(e.target.value)}
              sx={{ flex: 1, minWidth: 320 }}
            />
            <Button variant="primary" onClick={() => void handleLoadUrl()} disabled={loading}>
              {loading ? <Spinner /> : "Load"}
            </Button>
            <Button variant="outlined" onClick={handleResetBundled} disabled={loading}>
              Use bundled
            </Button>
          </Stack>
          {loadError && (
            <Alert severity="error" sx={{ mt: "10px" }}>
              Could not load catalog: {loadError}. The bundled snapshot is still in use.
            </Alert>
          )}
        </Box>

        {/* Skills catalog + build panel */}
        <Stack direction="row" sx={{ gap: "24px", alignItems: "flex-start", flexWrap: "wrap" }}>
          <Stack sx={{ gap: "12px", flex: 2, minWidth: 360 }}>
            <Typography variant="h6" sx={{ color: "#e6e9f2" }}>
              Skill catalog
            </Typography>
            {orderedGroups.map((group) => (
              <SkillGroupCard
                key={group.identifier}
                group={group}
                selectedVersion={selectedVersion[group.identifier] ?? group.latest.version}
                included={Boolean(included[group.identifier])}
                onVersionChange={onVersionChange}
                onToggle={onToggle}
              />
            ))}
          </Stack>

          <Stack sx={{ gap: "12px", flex: 1.4, minWidth: 340 }}>
            <Typography variant="h6" sx={{ color: "#e6e9f2" }}>
              Build the IoC way
            </Typography>
            <Box sx={PANEL}>
              <Stack direction="row" sx={{ gap: "8px", mb: "12px" }}>
                <Button
                  variant={buildMode === "overlay" ? "primary" : "outlined"}
                  onClick={() => setBuildMode("overlay")}
                >
                  Insertion overlay
                </Button>
                <Button
                  variant={buildMode === "agent" ? "primary" : "outlined"}
                  onClick={() => setBuildMode("agent")}
                >
                  Agent skills
                </Button>
              </Stack>

              {buildMode === "agent" ? (
                <InputField
                  size="small"
                  fullWidth
                  label="Agent name"
                  value={agentName}
                  onChange={(e) => setAgentName(e.target.value)}
                  sx={{ mb: "10px" }}
                />
              ) : (
                <Stack sx={{ gap: "10px", mb: "10px" }}>
                  <InputField
                    size="small"
                    fullWidth
                    label="Overlay name"
                    value={overlayName}
                    onChange={(e) => setOverlayName(e.target.value)}
                  />
                  <InputField
                    size="small"
                    fullWidth
                    label="Coordinator agent (gets initiator skills)"
                    value={coordinator}
                    onChange={(e) => setCoordinator(e.target.value)}
                  />
                  <InputField
                    size="small"
                    fullWidth
                    label="Specialist agents (get receiver skills)"
                    value={specialistsText}
                    onChange={(e) => setSpecialistsText(e.target.value)}
                    placeholder="schedule_agent, itinerary_agent, concierge_agent"
                  />
                </Stack>
              )}

              <Divider sx={{ borderColor: "rgba(255,255,255,0.08)", mb: "10px" }} />

              {selectedSkillNames.length === 0 ? (
                <Typography variant="body2" sx={{ color: "#8a90a6" }}>
                  Select one or more skills from the catalog to generate a manifest.
                </Typography>
              ) : (
                <>
                  <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center", mb: "6px" }}>
                    <Typography variant="caption" sx={{ color: "#9aa0b4" }}>
                      {selectedSkillNames.length} skill
                      {selectedSkillNames.length === 1 ? "" : "s"} selected
                      {buildMode === "overlay" &&
                        ` · ${initiatorSkills.length} initiator / ${receiverSkills.length} receiver`}
                    </Typography>
                    <CopyButton text={generatedYaml} title="Copy YAML" />
                  </Stack>
                  {buildMode === "overlay" && specialists.length === 0 && receiverSkills.length > 0 && (
                    <Alert severity="info" sx={{ mb: "10px" }}>
                      Add specialist agents to assign the receiver skill(s).
                    </Alert>
                  )}
                  <CodeBlock code={generatedYaml} language="yaml" />
                  <Collapse in={buildMode === "overlay"}>
                    <Typography variant="caption" sx={{ color: "#8a90a6", display: "block", mt: "8px" }}>
                      Apply with: <code>mas-ctl compile mas.yaml -o {overlayName || "overlay"}.yaml</code>
                    </Typography>
                  </Collapse>
                </>
              )}
            </Box>
          </Stack>
        </Stack>
      </Stack>
    </PageWithTitle>
  );
};

export default Protocols;
