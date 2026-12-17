//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { useMemo, useState } from "react";
import { Box, Button, GeneralSize, Link, Stack, Tag, Typography } from "@open-ui-kit/core";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";
import DrawIcon from "@mui/icons-material/Draw";
import HubIcon from "@mui/icons-material/Hub";
import ConstructionIcon from "@mui/icons-material/Construction";
import InsightsIcon from "@mui/icons-material/Insights";
import type { SvgIconComponent } from "@mui/icons-material";

import { ciscoBlue, teal, violet } from "@/components/CanvasBuilder/color-tokens";
import { OntologyExplorer } from "../ontology/OntologyExplorer";
import { DEMOS } from "../demos";

type StageId = "design" | "architecture" | "build" | "measure";

interface StageDef {
  id: StageId;
  label: string;
  descriptor: string;
  icon: SvgIconComponent;
  accent: string;
}

const BRAND_ACTIVE = "#1f92b7";

const STAGES: StageDef[] = [
  {
    id: "design",
    label: "Design",
    descriptor: "Describe the system",
    icon: DrawIcon,
    accent: ciscoBlue[50],
  },
  {
    id: "architecture",
    label: "Architecture",
    descriptor: "The IoC cognition stack",
    icon: HubIcon,
    accent: violet[40],
  },
  {
    id: "build",
    label: "Build",
    descriptor: "Assemble & run demos",
    icon: ConstructionIcon,
    accent: BRAND_ACTIVE,
  },
  {
    id: "measure",
    label: "Measure",
    descriptor: "Observe with SCOPE",
    icon: InsightsIcon,
    accent: teal[40],
  },
];

const PANEL = {
  background: "rgba(19, 26, 35, 0.72)",
  border: "1px solid rgba(255, 255, 255, 0.08)",
  borderRadius: "14px",
  backdropFilter: "blur(10px)",
  padding: "20px",
} as const;

function StageStepper({
  active,
  onSelect,
}: {
  active: StageId;
  onSelect: (id: StageId) => void;
}) {
  return (
    <Stack direction="row" sx={{ gap: "28px", mt: "10px", flexWrap: "wrap" }}>
      {STAGES.map((stage, index) => {
        const isActive = stage.id === active;
        const Icon = stage.icon;
        return (
          <Stack
            key={stage.id}
            onClick={() => onSelect(stage.id)}
            sx={{ cursor: "pointer", pb: "6px", borderBottom: `3px solid ${isActive ? BRAND_ACTIVE : "transparent"}` }}
          >
            <Stack direction="row" sx={{ alignItems: "center", gap: "8px" }}>
              <Icon sx={{ fontSize: 18, color: isActive ? "#eef1f8" : stage.accent }} />
              <Typography sx={{ color: isActive ? "#eef1f8" : "#bbc1c9", fontWeight: isActive ? 700 : 600 }}>
                {index + 1}. {stage.label}
              </Typography>
            </Stack>
            <Typography variant="caption" sx={{ color: "#8a90a6", ml: "26px" }}>
              {stage.descriptor}
            </Typography>
          </Stack>
        );
      })}
    </Stack>
  );
}

function LinkCard({
  title,
  body,
  actionLabel,
  onAction,
  accent,
}: {
  title: string;
  body: string;
  actionLabel: string;
  onAction: () => void;
  accent: string;
}) {
  return (
    <Box sx={{ ...PANEL, borderTop: `3px solid ${accent}`, flex: 1, minWidth: 280 }}>
      <Typography variant="h6" sx={{ color: "#eef1f8" }}>
        {title}
      </Typography>
      <Typography variant="body2" sx={{ color: "#aab0c4", mt: "8px", lineHeight: 1.6 }}>
        {body}
      </Typography>
      <Button variant="outlined" onClick={onAction} sx={{ mt: "16px" }}>
        {actionLabel}
      </Button>
    </Box>
  );
}

function DesignStage({ go }: { go: (seg: string) => void }) {
  return (
    <Stack sx={{ gap: "16px" }}>
      <Typography variant="body2" sx={{ color: "#aab0c4", maxWidth: 820, lineHeight: 1.7 }}>
        The description <i>is</i> the system. Write down the agents, their models, tools and skills, and
        how they talk to each other — then lay overlays on top to change one thing at a time without
        editing the original.
      </Typography>
      <Stack direction="row" sx={{ gap: "16px", flexWrap: "wrap" }}>
        <LinkCard
          title="Describe the agents"
          body="Open the canvas to lay out agents, models, tools and skills and generate the MAS and Agent manifests."
          actionLabel="Open Applications"
          onAction={() => go("applications")}
          accent={ciscoBlue[50]}
        />
        <LinkCard
          title="Change one thing"
          body="Author an overlay — add a skill, cap a budget, swap a model or inject a fault — that leaves the description untouched."
          actionLabel="Open Overlays"
          onAction={() => go("overlays")}
          accent={violet[40]}
        />
      </Stack>
    </Stack>
  );
}

function ArchitectureStage({ go }: { go: (seg: string) => void }) {
  return (
    <Stack sx={{ gap: "12px", height: "100%", minHeight: 0 }}>
      <Stack
        direction="row"
        sx={{ justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "8px" }}
      >
        <Stack>
          <Typography variant="h6" sx={{ color: "#eef1f8" }}>
            MAS execution ontology
          </Typography>
          <Typography variant="caption" sx={{ color: "#8a90a6" }}>
            The SCOPE semantic layer — classes, object properties and layers that normalise any run
            into one knowledge graph.
          </Typography>
        </Stack>
        <Button variant="outlined" onClick={() => go("protocols")}>
          Cognition Protocols
        </Button>
      </Stack>
      <Box sx={{ flex: 1, minHeight: 0 }}>
        <OntologyExplorer />
      </Box>
    </Stack>
  );
}

function BuildStage({ go, onOpenInStudio }: { go: (seg: string) => void; onOpenInStudio: () => void }) {
  return (
    <Stack sx={{ gap: "16px" }}>
      <Stack
        direction="row"
        sx={{ justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "8px" }}
      >
        <Typography variant="body2" sx={{ color: "#aab0c4", maxWidth: 720, lineHeight: 1.7 }}>
          Cognition Protocols demos. Each ships with recordings of the protocol run. Install the matching
          ACCORD / CONCORD skills, then open a demo as a starting point in the Studio.
        </Typography>
        <Button variant="outlined" onClick={() => go("protocols")}>
          Install protocol skills
        </Button>
      </Stack>
      <Box
        sx={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fill, minmax(300px, 1fr))",
          gap: "16px",
        }}
      >
        {DEMOS.map((demo) => (
          <Box key={demo.id} sx={{ ...PANEL, display: "flex", flexDirection: "column", gap: "8px" }}>
            <Stack direction="row" sx={{ gap: "6px", flexWrap: "wrap" }}>
              {demo.protocols.map((p) => {
                const color = p === "ACCORD" ? ciscoBlue[50] : violet[40];
                return (
                  <Tag
                    key={p}
                    size={GeneralSize.Small}
                    sx={{ color, background: `${color}22`, border: `1px solid ${color}66` }}
                  >
                    {p}
                  </Tag>
                );
              })}
            </Stack>
            <Typography variant="h6" sx={{ color: "#eef1f8" }}>
              {demo.title}
            </Typography>
            <Typography variant="body2" sx={{ color: "#aab0c4", lineHeight: 1.6, flex: 1 }}>
              {demo.tagline}
            </Typography>
            <Stack direction="row" sx={{ gap: "12px", alignItems: "center", mt: "4px" }}>
              <Button variant="outlined" onClick={onOpenInStudio}>
                Open in Studio
              </Button>
              <Link
                href={demo.docUrl}
                target="_blank"
                rel="noopener noreferrer"
                sx={{ color: "#649ef5", display: "inline-flex", alignItems: "center", gap: "3px", fontSize: "13px" }}
              >
                Watch recording <OpenInNewIcon sx={{ fontSize: 14 }} />
              </Link>
            </Stack>
          </Box>
        ))}
      </Box>
    </Stack>
  );
}

function MeasureStage({ go }: { go: (seg: string) => void }) {
  return (
    <Stack sx={{ gap: "16px" }}>
      <Typography variant="body2" sx={{ color: "#aab0c4", maxWidth: 820, lineHeight: 1.7 }}>
        SCOPE turns the runs into evidence. It reconstructs what the system did (observe), turns telemetry
        into anomaly and trajectory intelligence (explain), and recommends what to fix next. Run both
        versions on the same questions and compare.
      </Typography>
      <Stack direction="row" sx={{ gap: "16px", flexWrap: "wrap" }}>
        <LinkCard
          title="Run & compare"
          body="Define an experiment — a baseline and one or more overlays, run on the same questions several times — and compare the scores."
          actionLabel="Open Experiments"
          onAction={() => go("experiments")}
          accent={teal[40]}
        />
        <LinkCard
          title="Try it live"
          body="Chat with an agent in the Playground to sanity-check behaviour before measuring at scale."
          actionLabel="Open Playground"
          onAction={() => go("playground")}
          accent={ciscoBlue[50]}
        />
      </Stack>
    </Stack>
  );
}

/** The IoC journey: design, architecture, build and measure. */
export function ManageJourney({ go }: { go: (seg: string) => void }) {
  const [stage, setStage] = useState<StageId>("architecture");

  const stageContent = useMemo(() => {
    switch (stage) {
      case "design":
        return <DesignStage go={go} />;
      case "build":
        return <BuildStage go={go} onOpenInStudio={() => setStage("design")} />;
      case "measure":
        return <MeasureStage go={go} />;
      case "architecture":
      default:
        return <ArchitectureStage go={go} />;
    }
  }, [stage, go]);

  return (
    <Stack sx={{ gap: "16px", height: "100%", minHeight: 0 }}>
      <StageStepper active={stage} onSelect={setStage} />
      <Box sx={{ flex: 1, minHeight: 0, position: "relative" }}>
        <Box sx={{ position: "absolute", inset: 0, overflow: stage === "architecture" ? "hidden" : "auto" }}>
          {stageContent}
        </Box>
      </Box>
    </Stack>
  );
}
