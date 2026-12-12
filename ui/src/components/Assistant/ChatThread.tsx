//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { useEffect, useMemo, useRef, useState } from "react";
import AutoAwesomeIcon from "@mui/icons-material/AutoAwesome";
import {
  Box,
  Button,
  IconButton,
  Icons,
  InputField,
  List,
  ListItemButton,
  ListItemText,
  Paper,
  Spinner,
  Stack,
  Typography,
} from "@open-ui-kit/core";

import { useLocation, useNavigate } from "react-router";

import { scopeHref, useScopeId } from "@/api/scope";
import { useAssistant, type ThreadMessage } from "./AssistantProvider";
import { ASSISTANT_CANVAS_PATH, useRuns, useWorkflows, type CanvasObject, type WorkflowRun } from "./assistantApi";
import { RunCard } from "./RunCard";

function greeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

function suggestions(library?: string, app?: string): string[] {
  if (app) return [`What does ${app} do?`, "/review", "Run this app with a test question", "Which tools does it use?"];
  if (library) return ["What's in this library?", "/tour", "Which apps can I run here?", "/overview"];
  return ["/overview", "Which libraries have experiments?", "What can you do?"];
}

function Welcome() {
  const { context, send, setTab } = useAssistant();
  const { data: runs = [] } = useRuns();
  const waiting = runs.filter((r) => r.status === "awaiting_approval").length;
  return (
    <Stack sx={{ alignItems: "center", textAlign: "center", gap: 1.5, py: 4 }}>
      <Typography variant="h5" sx={{ fontWeight: 400 }}>
        {greeting()}
      </Typography>
      <Typography variant="body2" sx={{ color: "text.secondary" }}>
        {context.app
          ? `You're looking at ${context.library}:${context.app}.`
          : context.library
            ? `You're in the ${context.library} library.`
            : "Ask about your project or start a workflow."}
      </Typography>
      {waiting > 0 && (
        <>
          <Typography variant="body2">
            There {waiting === 1 ? "is" : "are"} <b>{waiting}</b> workflow step{waiting === 1 ? "" : "s"} waiting for
            your approval.
          </Typography>
          <Button size="small" variant="outlined" onClick={() => setTab("actions")}>
            Review actions
          </Button>
        </>
      )}
      <Stack direction="row" sx={{ flexWrap: "wrap", gap: 1, justifyContent: "center", mt: 1 }}>
        {suggestions(context.library, context.app).map((s) => (
          <Button key={s} size="small" variant="outlined" onClick={() => send(s)}>
            {s}
          </Button>
        ))}
      </Stack>
    </Stack>
  );
}

function Bubble({ msg }: { msg: ThreadMessage }) {
  if (msg.role === "user") {
    return (
      <Box sx={{ alignSelf: "flex-end", maxWidth: "85%", px: 1.5, py: 1, borderRadius: 2, bgcolor: "primary.dark" }}>
        <Typography variant="body2" sx={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}>
          {msg.content}
        </Typography>
      </Box>
    );
  }
  return (
    <Box sx={{ alignSelf: "stretch" }}>
      <Stack direction="row" sx={{ alignItems: "center", gap: 0.75, mb: 0.5 }}>
        <AutoAwesomeIcon sx={{ fontSize: 16, color: msg.role === "error" ? "error.main" : "info.main" }} />
        <Typography variant="caption" sx={{ fontWeight: 700 }}>
          AI Assistant
        </Typography>
        <Typography variant="caption" sx={{ color: "text.secondary" }}>
          {new Date(msg.at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}
        </Typography>
      </Stack>
      <Typography
        variant="body2"
        sx={{ whiteSpace: "pre-wrap", wordBreak: "break-word", color: msg.role === "error" ? "error.main" : undefined }}
      >
        {msg.content}
      </Typography>
    </Box>
  );
}

type Entry = { kind: "message"; at: string; msg: ThreadMessage } | { kind: "run"; at: string; run: WorkflowRun };

export function ChatThread({
  showRuns = true,
  compactObjects = false,
}: {
  showRuns?: boolean;
  /** Beside the canvas: list run results as rows to add, since the canvas shows the full tiles. */
  compactObjects?: boolean;
}) {
  const { messages, thinking, sessionRuns, addToCanvas, canvasItems } = useAssistant();
  const placed = useMemo(
    () => (compactObjects ? new Set(canvasItems.filter((i) => i.kind === "object").map((i) => i.id)) : undefined),
    [compactObjects, canvasItems],
  );
  const end = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();
  const scopeId = useScopeId();
  const { pathname } = useLocation();

  // Open the canvas so the tile is seen landing; from the side panel it would otherwise appear off screen.
  const addAndOpen = (object: CanvasObject) => {
    addToCanvas(object);
    const canvas = scopeId ? scopeHref(scopeId, ASSISTANT_CANVAS_PATH) : "";
    if (canvas && pathname !== canvas) navigate(canvas);
  };

  const entries = useMemo<Entry[]>(() => {
    const byId = new Map(sessionRuns.map((r) => [r.id, r]));
    const referenced = new Set(messages.map((m) => m.runId).filter(Boolean));
    const list: Entry[] = [];
    for (const msg of messages) {
      list.push({ kind: "message", at: msg.at, msg });
      const run = msg.runId ? byId.get(msg.runId) : undefined;
      if (run && showRuns) list.push({ kind: "run", at: msg.at, run });
    }
    if (showRuns) {
      for (const run of sessionRuns) {
        if (!referenced.has(run.id)) list.push({ kind: "run", at: run.created_at, run });
      }
    }
    return list.sort((a, b) => a.at.localeCompare(b.at));
  }, [messages, sessionRuns, showRuns]);

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [entries.length, thinking]);

  return (
    <Stack sx={{ gap: 2, p: 2 }}>
      {messages.length === 0 && <Welcome />}
      {entries.map((e) =>
        e.kind === "message" ? (
          <Bubble key={e.msg.id} msg={e.msg} />
        ) : (
          <RunCard key={`run-${e.run.id}`} run={e.run} compact onAddObject={addAndOpen} placed={placed} />
        ),
      )}
      {thinking && (
        <Stack direction="row" sx={{ gap: 1, alignItems: "center" }}>
          <Spinner size={16} />
          <Typography variant="body2" sx={{ color: "text.secondary" }}>
            Thinking…
          </Typography>
        </Stack>
      )}
      <div ref={end} />
    </Stack>
  );
}

export function PromptBox() {
  const { draft, setDraft, send, thinking } = useAssistant();
  const { data: catalog } = useWorkflows();
  const [highlight, setHighlight] = useState(0);

  const matches = useMemo(() => {
    const m = /^\/([a-z0-9-]*)$/.exec(draft);
    if (!m) return [];
    return (catalog?.workflows ?? []).filter((w) => w.command?.startsWith(`/${m[1]}`));
  }, [draft, catalog]);

  const choose = (command: string) => {
    setDraft(`${command} `);
    setHighlight(0);
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (matches.length > 0) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        setHighlight((h) => (h + (e.key === "ArrowDown" ? 1 : matches.length - 1)) % matches.length);
        return;
      }
      if (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey)) {
        e.preventDefault();
        choose(matches[Math.min(highlight, matches.length - 1)].command ?? "");
        return;
      }
    }
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void send(draft);
    }
  };

  return (
    <Box
      sx={{
        position: "relative",
        px: 2,
        pt: 1,
        pb: 2,
        borderTop: "1px solid #232c36",
        bgcolor: "#131a23cc",
        backdropFilter: "blur(25px)",
        boxShadow: "0 -2px 5px #00000059",
      }}
    >
      {matches.length > 0 && (
        <Paper sx={{ position: "absolute", bottom: "100%", left: 12, right: 12, mb: 0.5, zIndex: 2 }} elevation={4}>
          <List dense>
            {matches.map((w, i) => (
              <ListItemButton key={w.name} selected={i === highlight} onClick={() => choose(w.command ?? "")}>
                <ListItemText primary={`${w.command}  ${w.title}`} secondary={w.description} />
              </ListItemButton>
            ))}
          </List>
        </Paper>
      )}
      <Stack
        sx={{
          gap: 0.5,
          p: 1,
          bgcolor: "#1b232d80",
          border: "2px solid #ffffff1a",
          borderRadius: "16px",
          backdropFilter: "blur(25px)",
        }}
      >
        <InputField
          fullWidth
          multiline
          maxRows={6}
          size="small"
          variant="standard"
          autoComplete="off"
          placeholder="Ask anything, / for workflows"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKeyDown}
          disabled={thinking}
          sx={{
            px: 1,
            "&.MuiTextField-root .MuiInputBase-root": { marginTop: 0, fontSize: 16, lineHeight: "22px" },
            "& .MuiInput-underline:before, & .MuiInput-underline:after": { display: "none" },
            "& .MuiInputBase-root": { border: 0, bgcolor: "transparent", boxShadow: "none" },
            "& fieldset": { display: "none" },
          }}
        />
        <Stack direction="row" sx={{ justifyContent: "flex-end", pr: 0.5 }}>
          <IconButton
            aria-label="Send"
            color="primary"
            size="small"
            onClick={() => send(draft)}
            disabled={!draft.trim() || thinking}
          >
            <Icons.Send fontSize="small" />
          </IconButton>
        </Stack>
      </Stack>
      <Typography sx={{ display: "block", textAlign: "center", color: "#bbc1c9", fontSize: 12, lineHeight: "18px", mt: 0.5 }}>
        The assistant can make mistakes. Steps that run something always ask first.
      </Typography>
    </Box>
  );
}
