//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { useState } from "react";
import { Link as RouterLink } from "react-router";
import { Collapse } from "@mui/material";
import BlockIcon from "@mui/icons-material/Block";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import ErrorOutlineIcon from "@mui/icons-material/ErrorOutline";
import PanToolOutlinedIcon from "@mui/icons-material/PanToolOutlined";
import RadioButtonUncheckedIcon from "@mui/icons-material/RadioButtonUnchecked";
import { Box, Button, IconButton, Icons, Spinner, Stack, Typography, useTheme } from "@open-ui-kit/core";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import {
  assistantKeys,
  decideRun,
  OBJECT_MIME,
  type CanvasObject,
  type RunDecision,
  type StepRun,
  type StepStatus,
  type WorkflowRun,
} from "./assistantApi";
import { scopeHref, useScopeId } from "@/api/scope";
import { ObjectTile, typeLabel } from "./ObjectTile";

export function relativeTime(iso: string | null): string {
  if (!iso) return "";
  const seconds = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 1000));
  if (seconds < 45) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} minute${minutes === 1 ? "" : "s"} ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} hour${hours === 1 ? "" : "s"} ago`;
  return new Date(iso).toLocaleDateString();
}

const STATUS_TEXT: Record<StepStatus, string> = {
  pending: "Not started",
  running: "Running…",
  awaiting_approval: "Waiting for your approval",
  completed: "Completed",
  failed: "Failed",
  skipped: "Not approved",
  cancelled: "Cancelled",
};

function StepIcon({ status }: { status: StepStatus }) {
  const theme = useTheme();
  const sx = { fontSize: 20 };
  switch (status) {
    case "completed":
      return <CheckCircleIcon sx={{ ...sx, color: theme.palette.primary.main }} />;
    case "running":
      return <Spinner size={18} />;
    case "awaiting_approval":
      return <PanToolOutlinedIcon sx={{ ...sx, color: theme.palette.warning.main }} />;
    case "failed":
      return <ErrorOutlineIcon sx={{ ...sx, color: theme.palette.error.main }} />;
    case "skipped":
    case "cancelled":
      return <BlockIcon sx={{ ...sx, color: "text.disabled" }} />;
    default:
      return <RadioButtonUncheckedIcon sx={{ ...sx, color: "text.disabled" }} />;
  }
}

function outputText(output: unknown): string {
  if (output == null) return "";
  if (typeof output === "string") return output;
  const text = (output as { text?: unknown }).text;
  if (typeof text === "string") return text;
  return JSON.stringify(output, null, 2);
}

function StepRow({
  step,
  index,
  last,
  onDecide,
  busy,
}: {
  step: StepRun;
  index: number;
  last: boolean;
  onDecide: (d: RunDecision) => void;
  busy: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const detail = step.status === "failed" ? step.error : outputText(step.output);
  const when =
    step.status === "completed" ? `Completed ${relativeTime(step.finished_at)}` : STATUS_TEXT[step.status];

  return (
    <Stack direction="row" sx={{ gap: 1.5, alignItems: "stretch" }}>
      <Stack sx={{ alignItems: "center", width: 20, flexShrink: 0 }}>
        <Box sx={{ height: 20, display: "flex", alignItems: "center" }}>
          <StepIcon status={step.status} />
        </Box>
        {!last && <Box sx={{ flex: 1, width: "1px", bgcolor: "divider", my: 0.5, minHeight: 16 }} />}
      </Stack>
      <Box sx={{ flex: 1, minWidth: 0, pb: last ? 0 : 1.5 }}>
        <Stack direction="row" sx={{ alignItems: "center", gap: 0.5 }}>
          <IconButton
            size="small"
            onClick={() => setExpanded((v) => !v)}
            disabled={!detail}
            sx={{ p: 0.25 }}
            aria-label={expanded ? "Hide details" : "Show details"}
          >
            {expanded ? <Icons.KeyboardArrowDown fontSize="small" /> : <Icons.KeyboardArrowRight fontSize="small" />}
          </IconButton>
          <Typography variant="body2" sx={{ fontWeight: 600 }}>
            {index + 1}) {step.title}
          </Typography>
        </Stack>
        <Typography
          variant="caption"
          sx={{ display: "block", ml: 3.5, color: step.status === "failed" ? "error.main" : "text.secondary" }}
        >
          {when}
          {step.writes && step.status === "pending" ? " · needs approval" : ""}
        </Typography>
        {step.status === "awaiting_approval" && (
          <Box sx={{ ml: 3.5, mt: 1 }}>
            {step.message && (
              <Typography variant="body2" sx={{ mb: 1 }}>
                {step.message}
              </Typography>
            )}
            {step.writes && (
              <Typography variant="caption" sx={{ display: "block", mb: 1, color: "text.secondary" }}>
                This step runs <code>{step.action}</code>.
              </Typography>
            )}
            <Stack direction="row" sx={{ gap: 1 }}>
              <Button size="small" variant="primary" disabled={busy} onClick={() => onDecide("approve")}>
                Approve
              </Button>
              <Button size="small" variant="secondary" disabled={busy} onClick={() => onDecide("reject")}>
                Reject
              </Button>
            </Stack>
          </Box>
        )}
        <Collapse in={expanded && Boolean(detail)} unmountOnExit>
          <Box
            component="pre"
            sx={{
              ml: 3.5,
              mt: 1,
              p: 1,
              maxHeight: 240,
              overflow: "auto",
              fontSize: 12,
              fontFamily: "monospace",
              whiteSpace: "pre-wrap",
              wordBreak: "break-word",
              borderRadius: 1,
              background: "rgba(0, 0, 0, 0.3)",
            }}
          >
            {detail}
          </Box>
        </Collapse>
      </Box>
    </Stack>
  );
}

/** A run's result on the canvas: one line to add or drag, so the full tile lives only where it is placed. */
function ObjectRow({ object, placed, onAdd }: { object: CanvasObject; placed: boolean; onAdd?: (o: CanvasObject) => void }) {
  return (
    <Stack
      direction="row"
      className="nodrag nopan"
      draggable
      onDragStart={(e: React.DragEvent) => {
        e.dataTransfer.setData(OBJECT_MIME, JSON.stringify(object));
        e.dataTransfer.effectAllowed = "copyMove";
      }}
      data-testid={`row-${object.key}`}
      sx={{
        alignItems: "center",
        gap: 1,
        px: 1.5,
        py: 1,
        border: "1px solid #ffffff1a",
        borderRadius: "8px",
        bgcolor: "#131a23cc",
        cursor: "grab",
      }}
    >
      <Box sx={{ minWidth: 0, flex: 1 }}>
        <Typography sx={{ fontSize: 11, letterSpacing: 0.6, textTransform: "uppercase", color: "#99a4b2" }}>
          {typeLabel(object.type)}
        </Typography>
        <Typography noWrap sx={{ fontSize: 14, fontWeight: 700, color: "#c7d0db" }}>
          {object.title}
        </Typography>
        {object.subtitle && (
          <Typography noWrap sx={{ fontSize: 12, color: "#99a4b2" }}>
            {object.subtitle}
          </Typography>
        )}
      </Box>
      {placed ? (
        <Typography sx={{ fontSize: 12, color: "#99a4b2", flexShrink: 0 }}>On the canvas</Typography>
      ) : (
        onAdd && (
          <Button size="small" variant="secondary" onClick={() => onAdd(object)} sx={{ flexShrink: 0 }}>
            Add to canvas
          </Button>
        )
      )}
    </Stack>
  );
}

export function RunCard({
  run,
  compact = false,
  onAddObject,
  placed,
}: {
  run: WorkflowRun;
  compact?: boolean;
  onAddObject?: (object: CanvasObject) => void;
  /** On the canvas: the keys of objects already placed there. Results then show as rows, not full tiles. */
  placed?: Set<string>;
}) {
  const queryClient = useQueryClient();
  const scopeId = useScopeId();
  const decide = useMutation({
    mutationFn: (decision: RunDecision) => decideRun(run.id, decision),
    onSettled: () => queryClient.invalidateQueries({ queryKey: assistantKeys.runs }),
  });
  const active = run.status === "running" || run.status === "awaiting_approval";

  return (
    <Box
      sx={{
        border: 1,
        borderColor: run.status === "awaiting_approval" ? "warning.main" : "divider",
        borderRadius: 2,
        p: compact ? 1.5 : 2.5,
        bgcolor: "background.paper",
      }}
    >
      <Stack direction="row" sx={{ alignItems: "flex-start", justifyContent: "space-between", mb: 1.5, gap: 1 }}>
        <Box sx={{ minWidth: 0 }}>
          <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>
            {run.title}
          </Typography>
          <Typography variant="caption" sx={{ color: "text.secondary" }}>
            {run.adhoc ? "Ad-hoc workflow" : `${run.library}:${run.workflow}`}
            {Object.keys(run.inputs).length > 0 &&
              ` · ${Object.entries(run.inputs)
                .map(([k, v]) => `${k}=${v.length > 40 ? `${v.slice(0, 40)}…` : v}`)
                .join(", ")}`}
          </Typography>
        </Box>
        {active ? (
          <Button size="small" variant="outlined" disabled={decide.isPending} onClick={() => decide.mutate("cancel")}>
            Cancel
          </Button>
        ) : run.status === "failed" ? (
          <Button size="small" variant="outlined" disabled={decide.isPending} onClick={() => decide.mutate("retry")}>
            Retry
          </Button>
        ) : null}
      </Stack>

      {run.steps.map((step, i) => (
        <StepRow
          key={step.id}
          step={step}
          index={i}
          last={i === run.steps.length - 1}
          busy={decide.isPending}
          onDecide={(d) => decide.mutate(d)}
        />
      ))}

      {(run.summary || run.error) && (
        <Box sx={{ mt: 2 }}>
          <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 0.5 }}>
            {run.summary ? "Summary" : "What happened"}
          </Typography>
          <Typography
            variant="body2"
            sx={{ whiteSpace: "pre-wrap", color: run.summary ? "text.primary" : "error.main" }}
          >
            {run.summary || run.error}
          </Typography>
          {run.error?.includes("secret:") && scopeId && (
            <Typography
              component={RouterLink}
              to={`${scopeHref(scopeId, "control-panel")}?tab=keys`}
              variant="body2"
              sx={{ display: "inline-block", mt: 1 }}
            >
              Set the API key in Settings
            </Typography>
          )}
        </Box>
      )}
      {(run.objects?.length ?? 0) > 0 && (
        <Stack sx={{ mt: 2, gap: 1.5 }}>
          <Typography variant="caption" sx={{ color: "text.secondary" }}>
            {placed
              ? "Add the ones you want to the canvas, or drag one onto a tile there."
              : "Drag a tile onto another on the canvas to put it to work."}
          </Typography>
          {run.objects?.map((object) =>
            placed ? (
              <ObjectRow key={object.key} object={object} placed={placed.has(object.key)} onAdd={onAddObject} />
            ) : (
              <ObjectTile key={object.key} object={object} onAdd={onAddObject} />
            ),
          )}
        </Stack>
      )}
      {decide.error && (
        <Typography variant="caption" sx={{ color: "error.main", display: "block", mt: 1 }}>
          {decide.error instanceof Error ? decide.error.message : String(decide.error)}
        </Typography>
      )}
    </Box>
  );
}
