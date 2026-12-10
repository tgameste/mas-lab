//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { useState } from "react";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import LinkedInIcon from "@mui/icons-material/LinkedIn";
import { Box, Button, InputField, Stack, Typography } from "@open-ui-kit/core";

import { OBJECT_MIME, type CanvasObject } from "./assistantApi";

export const TILE_WIDTH = 360;

const TYPE_LABEL: Record<string, string> = {
  contact: "Contact",
  company: "Company",
  event: "Event",
  flow: "Gong flow",
  offer: "Offer draft",
  enrollment: "Enrollment",
};

/** The long-text field shown as the tile's body, and the facts listed under it. */
const VIEWS: Record<string, { body?: string; facts: string[] }> = {
  contact: { body: "executive_bio", facts: [] },
  company: { body: "about", facts: ["total_pipeline_usd", "opportunity_count", "primary_stage", "pipeline_narrative"] },
  event: { facts: ["starts_at", "city", "state", "package", "seats_available", "face_value_usd"] },
  flow: { facts: ["purpose", "duration_days", "step_count"] },
  offer: { body: "body", facts: ["status", "contact_email", "starts_at", "seats", "value_usd", "note"] },
  enrollment: { facts: ["status", "contact_email", "first_step", "note"] },
};

const IDENTITY_COLOR: Record<string, string> = { HIGH: "success.main", MEDIUM: "warning.main", LOW: "error.main" };

const glass = {
  width: TILE_WIDTH,
  maxWidth: "100%",
  boxSizing: "border-box",
  bgcolor: "#131a23cc",
  border: "1px solid #ffffff26",
  borderRadius: "8px",
  p: 2,
  boxShadow: "0 4px 12px #0000001a",
  backdropFilter: "blur(20px)",
  textAlign: "left",
} as const;

const label = (key: string) => key.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

function text(value: unknown, key = ""): string {
  if (value == null || value === "") return "";
  if (typeof value === "number" && key.endsWith("_usd")) return `$${value.toLocaleString()}`;
  if (typeof value === "string" && key.endsWith("_at") && !Number.isNaN(Date.parse(value))) {
    return new Date(value).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
  }
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") return String(value);
  if (Array.isArray(value)) return value.map((v) => text(v)).filter(Boolean).join("; ");
  return Object.entries(value as Record<string, unknown>)
    .map(([k, v]) => `${label(k)}: ${text(v, k)}`)
    .join(", ");
}

function factKeys(object: CanvasObject): string[] {
  const view = VIEWS[object.type];
  if (view) return view.facts;
  return Object.keys(object.fields).filter((k) => typeof object.fields[k] !== "object");
}

/** The tile as plain text, for the clipboard. */
export function typeLabel(type: string) {
  return TYPE_LABEL[type] ?? label(type);
}

export function objectText(object: CanvasObject, body?: string): string {
  const main = body ?? text(object.fields[VIEWS[object.type]?.body ?? ""]);
  const facts = factKeys(object)
    .map((k) => [k, text(object.fields[k], k)])
    .filter(([, v]) => v)
    .map(([k, v]) => `${label(k)}: ${v}`);
  return [object.title, object.subtitle, main, ...facts].filter(Boolean).join("\n\n");
}

function ContactFooter({ fields }: { fields: Record<string, unknown> }) {
  const identity = text(fields.identity_confidence).toUpperCase();
  const words = text(fields.executive_bio).split(/\s+/).filter(Boolean).length;
  const parts = [text(fields.location), words ? `${words} words` : "", text(fields.email)].filter(Boolean);
  return (
    <Stack direction="row" sx={{ flexWrap: "wrap", columnGap: 1.5, rowGap: 0.5, mt: 1.5, fontSize: 12, color: "#99a4b2" }}>
      {parts.slice(0, 1).map((p) => (
        <span key={p}>{p}</span>
      ))}
      {identity && (
        <Box component="span" sx={{ color: IDENTITY_COLOR[identity] ?? "text.secondary", fontWeight: 600 }}>
          Identity {identity}
        </Box>
      )}
      {parts.slice(1).map((p) => (
        <span key={p}>{p}</span>
      ))}
    </Stack>
  );
}

export function ObjectTile({
  object,
  draggable = true,
  highlight = false,
  onAdd,
  actions,
}: {
  object: CanvasObject;
  /** HTML drag (chat, run cards). Canvas nodes move with the canvas's own drag instead. */
  draggable?: boolean;
  /** Something is being dragged over this tile and it can take the drop. */
  highlight?: boolean;
  onAdd?: (object: CanvasObject) => void;
  /** More buttons for the tile's button row. */
  actions?: React.ReactNode;
}) {
  const { fields } = object;
  const bodyKey = VIEWS[object.type]?.body;
  const [body, setBody] = useState(() => text(bodyKey ? fields[bodyKey] : ""));
  const [expanded, setExpanded] = useState(false);
  const [copied, setCopied] = useState(false);
  const linkedin = text(fields.linkedin_url);
  const subtitle =
    object.type === "contact" && fields.company && !object.subtitle.includes(text(fields.company))
      ? [object.subtitle, text(fields.company)].filter(Boolean).join(" · ")
      : object.subtitle;
  const identity = text(fields.identity_confidence).toUpperCase();
  const steps = object.type === "flow" && Array.isArray(fields.steps) ? (fields.steps as unknown[]) : [];
  const facts = factKeys(object)
    .map((k) => [k, text(fields[k], k)] as const)
    .filter(([, v]) => v);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(objectText(object, body));
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // clipboard unavailable
    }
  };

  return (
    <Box
      data-testid={`object-${object.key}`}
      className={draggable ? "nodrag nopan" : undefined}
      draggable={draggable}
      onDragStart={(e: React.DragEvent) => {
        e.dataTransfer.setData(OBJECT_MIME, JSON.stringify(object));
        e.dataTransfer.effectAllowed = "copyMove";
      }}
      sx={{
        ...glass,
        cursor: draggable ? "grab" : "inherit",
        ...(highlight && { borderColor: "primary.main", boxShadow: "0 0 0 2px rgba(73, 150, 255, 0.45)" }),
      }}
    >
      <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "flex-start", gap: 1 }}>
        <Box sx={{ minWidth: 0 }}>
          <Typography sx={{ fontSize: 11, letterSpacing: 0.6, textTransform: "uppercase", color: "#99a4b2" }}>
            {typeLabel(object.type)}
          </Typography>
          <Typography sx={{ fontWeight: 700, fontSize: 16, lineHeight: "22px", color: "#c7d0db" }}>
            {object.title}
          </Typography>
          {subtitle && <Typography sx={{ fontSize: 14, lineHeight: "20px", color: "#99a4b2" }}>{subtitle}</Typography>}
        </Box>
        {/^https:\/\/(www\.)?linkedin\.com\//.test(linkedin) && (
          <Button
            size="small"
            variant="secondary"
            startIcon={<LinkedInIcon fontSize="small" />}
            onClick={() => window.open(linkedin, "_blank", "noopener,noreferrer")}
          >
            LinkedIn
          </Button>
        )}
      </Stack>

      {object.type === "contact" && identity && identity !== "HIGH" && text(fields.identity_note) && (
        <Typography sx={{ mt: 1, fontSize: 12, lineHeight: "18px", color: IDENTITY_COLOR[identity] ?? "warning.main" }}>
          Verify before outreach: {text(fields.identity_note)}
        </Typography>
      )}

      {object.type === "offer" ? (
        <InputField
          fullWidth
          multiline
          minRows={3}
          maxRows={10}
          size="small"
          value={body}
          onChange={(e) => setBody(e.target.value)}
          sx={{ mt: 1.5 }}
          inputProps={{ "aria-label": "Offer text", className: "nodrag nowheel" }}
        />
      ) : (
        body && (
          <Box sx={{ mt: 1.5 }}>
            <Typography
              sx={{
                fontSize: 13,
                lineHeight: "20px",
                color: "#c7d0db",
                whiteSpace: "pre-wrap",
                ...(!expanded && { display: "-webkit-box", WebkitLineClamp: 6, WebkitBoxOrient: "vertical", overflow: "hidden" }),
              }}
            >
              {body}
            </Typography>
            {body.length > 400 && (
              <Button size="small" variant="outlined" onClick={() => setExpanded((v) => !v)} sx={{ mt: 1 }}>
                {expanded ? "Show less" : "Show more"}
              </Button>
            )}
          </Box>
        )
      )}

      {steps.length > 0 && (
        <Box component="ol" sx={{ m: 0, mt: 1.5, pl: 2.5, fontSize: 12, lineHeight: "18px", color: "#c7d0db" }}>
          {steps.map((s, i) => (
            <li key={i}>{text(s)}</li>
          ))}
        </Box>
      )}

      {facts.length > 0 && (
        <Stack sx={{ mt: 1.5, gap: 0.5 }}>
          {facts.map(([k, v]) => (
            <Typography key={k} sx={{ fontSize: 12, lineHeight: "18px", color: "#99a4b2" }}>
              <Box component="span" sx={{ fontWeight: 600, color: "#ecf0f5" }}>
                {label(k)}:
              </Box>{" "}
              {v}
            </Typography>
          ))}
        </Stack>
      )}

      {object.type === "contact" && <ContactFooter fields={fields} />}

      <Stack direction="row" sx={{ gap: 1, mt: 1.5, flexWrap: "wrap" }}>
        {onAdd && (
          <Button size="small" variant="secondary" onClick={() => onAdd(object)}>
            Add to canvas
          </Button>
        )}
        <Button size="small" variant="outlined" startIcon={<ContentCopyIcon fontSize="small" />} onClick={copy}>
          {copied ? "Copied" : "Copy"}
        </Button>
        {actions}
      </Stack>
    </Box>
  );
}
