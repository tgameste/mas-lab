//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { Fragment } from "react";
import { Box, IconButton, Link, Stack, Tooltip, Typography } from "@open-ui-kit/core";
import AutoFixHighIcon from "@mui/icons-material/AutoFixHigh";
import ChevronRightIcon from "@mui/icons-material/ChevronRight";
import AddIcon from "@mui/icons-material/Add";
import ArrowUpwardIcon from "@mui/icons-material/ArrowUpward";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";

import type { FlowKind } from "../draft/agentDraft";
import { blueprintsFor, type Blueprint } from "../draft/blueprints";
import { BRAND_GRADIENT, GLASS, HeroHeading, STUDIO_ACCENT, STUDIO_TEXT } from "../landing/visuals";

const PLACEHOLDER: Record<FlowKind, string> = {
  agent:
    "Build a Meraki operations agent that reviews alerts and device health, prioritizes issues, and sends a concise report every day at 9:00 AM Pacific.",
  app: "Build an incident war room app where specialists investigate an outage in parallel and agree on the root cause before reporting.",
};

function QuickStartChip({ bp, selected, onSelect }: { bp: Blueprint; selected: boolean; onSelect: () => void }) {
  return (
    <Box
      component="button"
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      title={bp.title}
      sx={{
        ...GLASS,
        flex: "1 0 0",
        minWidth: 208,
        display: "flex",
        alignItems: "center",
        gap: "8px",
        px: "12px",
        py: "8px",
        borderRadius: "1000px",
        cursor: "pointer",
        color: STUDIO_TEXT.medium,
        font: "inherit",
        textAlign: "left",
        borderColor: selected ? STUDIO_ACCENT.cyanBorder : "#414a56",
        "&:hover": { borderColor: "#6b7685" },
        "&:focus-visible": { outline: `2px solid ${STUDIO_ACCENT.cyanBorder}`, outlineOffset: 2 },
      }}
    >
      <AutoFixHighIcon sx={{ fontSize: 16 }} />
      <Typography
        noWrap
        sx={{ flex: 1, minWidth: 0, fontSize: 14, lineHeight: "20px", fontWeight: 600, color: STUDIO_TEXT.medium }}
      >
        {bp.title}
      </Typography>
      <ChevronRightIcon sx={{ fontSize: 16, color: STUDIO_TEXT.link }} />
    </Box>
  );
}

/** The approved prompt, with each `{slot}` rendered as a constrained inline choice. */
function GovernedPrompt({
  bp,
  values,
  onSlotChange,
}: {
  bp: Blueprint;
  values: Record<string, string>;
  onSlotChange: (slotId: string, value: string) => void;
}) {
  const parts = bp.prompt.split(/(\{\w+\})/g);
  return (
    <Typography component="div" sx={{ fontSize: 16, lineHeight: "30px", color: STUDIO_TEXT.strong }}>
      {parts.map((part, index) => {
        const match = /^\{(\w+)\}$/.exec(part);
        const slot = match ? bp.slots.find((s) => s.id === match[1]) : undefined;
        if (!slot) return <Fragment key={index}>{part}</Fragment>;
        return (
          <Box
            key={index}
            component="select"
            aria-label={slot.label}
            value={values[slot.id] ?? ""}
            onChange={(e: React.ChangeEvent<HTMLSelectElement>) => onSlotChange(slot.id, e.target.value)}
            sx={{
              font: "inherit",
              color: STUDIO_ACCENT.cyanBorder,
              background: "rgba(74, 217, 217, 0.08)",
              border: "1px solid rgba(74, 217, 217, 0.35)",
              borderRadius: "8px",
              px: "6px",
              mx: "2px",
              cursor: "pointer",
              "& option": { color: "#0b1118" },
            }}
          >
            {slot.options.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Box>
        );
      })}
    </Typography>
  );
}

export function ShapePrompt({
  kind,
  selected,
  slotValues,
  onSelect,
  onSlotChange,
  onBuild,
}: {
  kind: FlowKind;
  selected: Blueprint | undefined;
  slotValues: Record<string, string>;
  onSelect: (bp: Blueprint) => void;
  onSlotChange: (slotId: string, value: string) => void;
  onBuild: () => void;
}) {
  const quickStarts = blueprintsFor(kind);
  return (
    <Stack sx={{ gap: "16px", maxWidth: 741, width: "100%" }}>
      <HeroHeading lead="Shape the" accent={kind === "agent" ? "agent." : "app."} />

      <Stack sx={{ gap: "8px" }}>
        <Typography sx={{ fontSize: 14, lineHeight: "20px", fontWeight: 600, color: STUDIO_TEXT.brand }}>
          Quick start
        </Typography>
        <Stack direction="row" sx={{ gap: "12px", flexWrap: "wrap" }}>
          {quickStarts.map((bp) => (
            <QuickStartChip key={bp.id} bp={bp} selected={selected?.id === bp.id} onSelect={() => onSelect(bp)} />
          ))}
        </Stack>
      </Stack>

      <Stack
        sx={{
          minHeight: 176,
          p: "24px",
          gap: "12px",
          borderRadius: "16px",
          border: "1px solid transparent",
          background: `linear-gradient(76.6deg, rgba(15, 19, 37, 0.9) 0%, rgba(18, 16, 29, 0.94) 49%, rgba(26, 20, 30, 0.98) 98%) padding-box, ${BRAND_GRADIENT} border-box`,
        }}
      >
        <Stack direction="row" sx={{ gap: "4px", alignItems: "flex-start", flex: 1 }}>
          <Tooltip title="Attachments are turned off in this environment">
            <span>
              <IconButton size="small" disabled aria-label="Attach" sx={{ color: STUDIO_TEXT.weak }}>
                <AddIcon sx={{ fontSize: 18 }} />
              </IconButton>
            </span>
          </Tooltip>
          {selected ? (
            <GovernedPrompt bp={selected} values={slotValues} onSlotChange={onSlotChange} />
          ) : (
            <Typography sx={{ fontSize: 16, lineHeight: "22px", color: STUDIO_TEXT.weak, pt: "3px" }}>
              {PLACEHOLDER[kind]}
            </Typography>
          )}
        </Stack>
        <Stack direction="row" sx={{ gap: "10px", alignItems: "center" }}>
          <Typography sx={{ flex: 1, fontSize: 16, lineHeight: "22px", color: STUDIO_TEXT.weak }}>
            {selected
              ? "Adjust the highlighted choices, then build to review the spec."
              : "This environment runs approved prompts only. Choose a Quick start prompt above."}
          </Typography>
          <Tooltip title={selected ? "Build the spec" : "Choose a Quick start prompt first"}>
            <span>
              <IconButton
                aria-label="Build"
                disabled={!selected}
                onClick={onBuild}
                sx={{
                  width: 34,
                  height: 34,
                  borderRadius: "8px",
                  background: "#5b8def",
                  color: "#0b1118",
                  "&:hover": { background: "#79a3f3" },
                  "&.Mui-disabled": { background: "rgba(91, 141, 239, 0.35)", color: "rgba(11, 17, 24, 0.6)" },
                }}
              >
                <ArrowUpwardIcon sx={{ fontSize: 20 }} />
              </IconButton>
            </span>
          </Tooltip>
        </Stack>
      </Stack>

      {selected?.demoUrl && (
        <Link
          href={selected.demoUrl}
          target="_blank"
          rel="noopener noreferrer"
          sx={{ color: STUDIO_TEXT.link, fontSize: 13, display: "inline-flex", alignItems: "center", gap: "4px" }}
        >
          See this pattern in the Cognition Protocols demo <OpenInNewIcon sx={{ fontSize: 14 }} />
        </Link>
      )}
    </Stack>
  );
}
