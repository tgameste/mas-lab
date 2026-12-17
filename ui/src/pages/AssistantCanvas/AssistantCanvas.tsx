//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ReactFlow,
  ReactFlowProvider,
  useNodesState,
  useReactFlow,
  useViewport,
  type FitViewOptions,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import AddIcon from "@mui/icons-material/Add";
import AutoAwesomeIcon from "@mui/icons-material/AutoAwesome";
import DashboardOutlinedIcon from "@mui/icons-material/DashboardOutlined";
import FormatListBulletedIcon from "@mui/icons-material/FormatListBulleted";
import MoreHorizIcon from "@mui/icons-material/MoreHoriz";
import RemoveIcon from "@mui/icons-material/Remove";
import {
  Box,
  Button,
  Divider,
  IconButton,
  Icons,
  ListSubheader,
  Menu,
  MenuItem,
  Paper,
  Stack,
  Typography,
} from "@open-ui-kit/core";

import ellipseLeft from "./glow/ellipse-left.svg";
import ellipseRight from "./glow/ellipse-right.svg";
import dotGrid from "./glow/dot-grid.png";
import { ChatThread, ObjectTile, PromptBox, TILE_WIDTH, useAssistant } from "@/components/Assistant";
import { ActionsTab } from "@/components/Assistant/ActionsTab";
import {
  dropHints,
  dropWorkflows,
  OBJECT_MIME,
  tileWorkflows,
  useRuns,
  useWorkflows,
  type CanvasItem,
  type CanvasObject,
  type WorkflowSummary,
} from "@/components/Assistant/assistantApi";

type ObjectNode = Node<
  {
    object: CanvasObject;
    highlight: boolean;
    onRemove: (id: string) => void;
    onAsk: (o: CanvasObject) => void;
    onStarted: () => void;
  },
  "object"
>;

const glass = { bgcolor: "#131a23cc", backdropFilter: "blur(20px)", boxShadow: "0 3px 8px #0000007a" } as const;

function GlowBand({ src, offset }: { src: string; offset: string }) {
  return (
    <Box
      aria-hidden
      sx={{
        position: "absolute",
        bottom: "-515px",
        left: offset,
        width: 1697,
        height: 593,
        transform: "translateX(-50%)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        pointerEvents: "none",
      }}
    >
      <Box sx={{ width: 593, height: 1697, transform: "rotate(-90deg)", position: "relative", flex: "none" }}>
        <Box sx={{ position: "absolute", inset: "-11.79% -33.73%" }}>
          <Box component="img" alt="" src={src} sx={{ display: "block", width: "100%", height: "100%", maxWidth: "none" }} />
        </Box>
      </Box>
    </Box>
  );
}

function CanvasGlow() {
  return (
    <Box aria-hidden sx={{ position: "absolute", inset: 0, overflow: "hidden", bgcolor: "#000", pointerEvents: "none" }}>
      <GlowBand src={ellipseLeft} offset="calc(50% - 98.5px)" />
      <GlowBand src={ellipseRight} offset="calc(50% + 161.5px)" />
      <Box
        sx={{
          position: "absolute",
          inset: 0,
          opacity: 0.25,
          backgroundImage: `url(${dotGrid})`,
          backgroundSize: "104px 104px",
          backgroundPosition: "top left",
        }}
      />
      <Box
        sx={{
          position: "absolute",
          top: 0,
          left: 0,
          width: "100%",
          height: 114,
          background: "linear-gradient(to bottom, #000000e6 0%, #00000000 56.5%)",
        }}
      />
    </Box>
  );
}
const INSET = 16;
const NAV_HEIGHT = 50;
const WINDOW_WIDTH = 432;

function ZoomControls() {
  const { zoomIn, zoomOut } = useReactFlow();
  const { zoom } = useViewport();
  const divider = <Box sx={{ width: "1px", height: 24, bgcolor: "#ffffff26" }} />;
  const control = { width: 40, height: 40, borderRadius: 0, color: "#bbc1c9" };
  return (
    <Stack
      direction="row"
      sx={{ ...glass, position: "absolute", right: INSET, bottom: INSET, zIndex: 5, borderRadius: "8px", alignItems: "center", overflow: "hidden" }}
    >
      <IconButton aria-label="Zoom out" onClick={() => void zoomOut({ duration: 200 })} sx={control}>
        <RemoveIcon sx={{ fontSize: 20 }} />
      </IconButton>
      {divider}
      <Typography sx={{ width: 48, textAlign: "center", fontSize: 14, lineHeight: "20px", color: "#bbc1c9" }}>
        {Math.round(zoom * 100)}%
      </Typography>
      {divider}
      <IconButton aria-label="Zoom in" onClick={() => void zoomIn({ duration: 200 })} sx={control}>
        <AddIcon sx={{ fontSize: 20 }} />
      </IconButton>
    </Stack>
  );
}

function TileActions({
  object,
  onAsk,
  onStarted,
}: {
  object: CanvasObject;
  onAsk: (o: CanvasObject) => void;
  onStarted: () => void;
}) {
  const { runWorkflow } = useAssistant();
  const { data: catalog } = useWorkflows();
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const [busy, setBusy] = useState(false);
  const workflows = catalog?.workflows ?? [];
  const starts = tileWorkflows(workflows, object);
  const hints = dropHints(workflows, object);

  const start = async (workflow: WorkflowSummary) => {
    setAnchor(null);
    setBusy(true);
    const run = await runWorkflow(workflow.name, {}, { subject: object });
    setBusy(false);
    if (run) onStarted();
  };

  return (
    <>
      <Button
        className="nodrag"
        size="small"
        variant="secondary"
        disabled={busy}
        aria-label={`Actions for ${object.title}`}
        endIcon={<Icons.KeyboardArrowDown fontSize="small" />}
        onClick={(e) => setAnchor(e.currentTarget)}
      >
        {busy ? "Starting…" : "Actions"}
      </Button>
      <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)}>
        {starts.length > 0 && <ListSubheader>Start</ListSubheader>}
        {starts.map((w) => (
          <MenuItem key={w.name} onClick={() => void start(w)}>
            {w.title}
          </MenuItem>
        ))}
        {starts.length > 0 && <Divider />}
        <MenuItem
          onClick={() => {
            setAnchor(null);
            onAsk(object);
          }}
        >
          Ask the assistant about this
        </MenuItem>
        {hints.length > 0 && <Divider />}
        {hints.length > 0 && <ListSubheader>On the canvas</ListSubheader>}
        {hints.map(({ workflow, hint }) => (
          <MenuItem key={`${workflow.name}:${hint}`} disabled>
            {hint}: {workflow.title}
          </MenuItem>
        ))}
      </Menu>
    </>
  );
}

function ObjectNodeView({ id, data }: NodeProps<ObjectNode>) {
  return (
    <Box sx={{ position: "relative" }}>
      <ObjectTile
        object={data.object}
        draggable={false}
        highlight={data.highlight}
        actions={<TileActions object={data.object} onAsk={data.onAsk} onStarted={data.onStarted} />}
      />
      <IconButton
        className="nodrag"
        size="small"
        aria-label={`Remove ${data.object.title} from the canvas`}
        onClick={() => data.onRemove(id)}
        sx={{
          position: "absolute",
          top: -10,
          right: -10,
          p: 0.25,
          bgcolor: "#1b232d",
          border: "1px solid #ffffff26",
          "&:hover": { bgcolor: "#232c36" },
        }}
      >
        <Icons.Close fontSize="small" />
      </IconButton>
    </Box>
  );
}

const nodeTypes = { object: ObjectNodeView };

interface PendingDrop {
  subject: CanvasObject;
  target: CanvasObject;
  workflows: WorkflowSummary[];
}

function Canvas({
  fit,
  onAsk,
  onStarted,
}: {
  fit: FitViewOptions;
  onAsk: (o: CanvasObject) => void;
  onStarted: () => void;
}) {
  const { canvasItems, setCanvasItems, addToCanvas, runWorkflow } = useAssistant();
  const { data: catalog } = useWorkflows();
  const { screenToFlowPosition, getIntersectingNodes, fitView } = useReactFlow<ObjectNode>();
  const [hover, setHover] = useState<string | null>(null);
  const [pending, setPending] = useState<PendingDrop | null>(null);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const dragStart = useRef<{ x: number; y: number } | null>(null);

  const remove = useCallback((id: string) => setCanvasItems((items) => items.filter((i) => i.id !== id)), [setCanvasItems]);

  const derived = useMemo<ObjectNode[]>(
    () =>
      canvasItems
      .filter((i): i is CanvasItem & { object: CanvasObject } => i.kind === "object" && Boolean(i.object))
      .map((i) => ({
        id: i.id,
        type: "object",
        position: { x: i.x, y: i.y },
        data: { object: i.object, highlight: hover === i.id, onRemove: remove, onAsk, onStarted },
      })),
    [canvasItems, hover, remove, onAsk, onStarted],
  );

  const [nodes, setNodes, onNodesChange] = useNodesState<ObjectNode>([]);
  useEffect(() => {
    setNodes((prev) => {
      const current = new Map(prev.map((n) => [n.id, n]));
      return derived.map((n) => {
        const was = current.get(n.id);
        if (!was) return n;
        return { ...n, measured: was.measured, ...(was.dragging && { position: was.position, dragging: true }) } as ObjectNode;
      });
    });
  }, [derived, setNodes]);

  const count = derived.length;
  const seen = useRef(0);
  useEffect(() => {
    const grew = count > seen.current;
    seen.current = count;
    if (!grew) return;
    const timer = setTimeout(() => void fitView({ ...fit, duration: 300 }), 50);
    return () => clearTimeout(timer);
  }, [count, fit, fitView]);

  useEffect(() => {
    void fitView({ ...fit, duration: 300 });
  }, [fit, fitView]);

  const offer = useCallback(
    (subject: CanvasObject, target: CanvasObject) => {
      const workflows = catalog?.workflows ?? [];
      const forward = dropWorkflows(workflows, subject, target);
      const reverse = forward.length ? [] : dropWorkflows(workflows, target, subject);
      if (forward.length) setPending({ subject, target, workflows: forward });
      else if (reverse.length) setPending({ subject: target, target: subject, workflows: reverse });
      else setNotice(`Nothing takes a ${subject.type} dropped on a ${target.type}.`);
    },
    [catalog],
  );

  const objectAt = (rect: { x: number; y: number; width: number; height: number }, except: string) =>
    getIntersectingNodes(rect).find((n): n is ObjectNode => n.type === "object" && n.id !== except);

  const onDragOver = (e: React.DragEvent) => {
    if (!e.dataTransfer.types.includes(OBJECT_MIME)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
    const p = screenToFlowPosition({ x: e.clientX, y: e.clientY });
    setHover(objectAt({ ...p, width: 1, height: 1 }, "")?.id ?? null);
  };

  const onDrop = (e: React.DragEvent) => {
    const raw = e.dataTransfer.getData(OBJECT_MIME);
    if (!raw) return;
    e.preventDefault();
    setHover(null);
    let subject: CanvasObject;
    try {
      subject = JSON.parse(raw) as CanvasObject;
    } catch {
      return;
    }
    const p = screenToFlowPosition({ x: e.clientX, y: e.clientY });
    const target = objectAt({ ...p, width: 1, height: 1 }, subject.key);
    if (target) offer(subject, target.data.object);
    else addToCanvas(subject, { x: p.x - TILE_WIDTH / 2, y: p.y - 40 });
  };

  const onNodeDrag = (_: unknown, node: ObjectNode) => setHover(objectAt(rectOf(node), node.id)?.id ?? null);

  const onNodeDragStop = (_: unknown, node: ObjectNode) => {
    setHover(null);
    const target = objectAt(rectOf(node), node.id);
    if (target) {
      const back = dragStart.current ?? node.position;
      setNodes((prev) => prev.map((n) => (n.id === node.id ? { ...n, position: back } : n)));
      offer(node.data.object, target.data.object);
      return;
    }
    const { x, y } = node.position;
    setCanvasItems((items) => items.map((i) => (i.id === node.id ? { ...i, x, y } : i)));
  };

  const start = async (workflow: WorkflowSummary) => {
    if (!pending) return;
    setBusy(true);
    const run = await runWorkflow(workflow.name, {}, { subject: pending.subject, target: pending.target });
    setBusy(false);
    setPending(null);
    if (run) onStarted();
  };

  return (
    <Box
      sx={{
        position: "absolute",
        inset: 0,
        bgcolor: "#000",
        "& .react-flow": { background: "transparent" },
      }}
      onDragOver={onDragOver}
      onDrop={onDrop}
      onDragLeave={() => setHover(null)}
    >
      <CanvasGlow />
      <ReactFlow
        style={{ background: "transparent" }}
        nodes={nodes}
        nodeTypes={nodeTypes}
        onNodesChange={onNodesChange}
        onNodeDragStart={(_, node) => (dragStart.current = { ...node.position })}
        onNodeDrag={onNodeDrag}
        onNodeDragStop={onNodeDragStop}
        fitView
        fitViewOptions={fit}
        minZoom={0.2}
        maxZoom={1.5}
        proOptions={{ hideAttribution: true }}
        nodesConnectable={false}
        colorMode="dark"
      />
      <ZoomControls />

      {pending && (
        <Paper
          elevation={8}
          role="dialog"
          aria-label="Choose what to do"
          sx={{ position: "absolute", top: 64, left: "50%", transform: "translateX(-50%)", zIndex: 10, p: 2.5, width: 440 }}
        >
          <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 0.5 }}>
            {pending.subject.title} → {pending.target.title}
          </Typography>
          <Typography variant="body2" sx={{ color: "text.secondary", mb: 1.5 }}>
            Choose what to do. The run asks for your approval before any agent works.
          </Typography>
          <Stack sx={{ gap: 1 }}>
            {pending.workflows.map((w) => (
              <Button key={w.name} variant="primary" disabled={busy} onClick={() => void start(w)}>
                {w.title}
              </Button>
            ))}
            {pending.workflows.length === 1 && (
              <Typography variant="caption" sx={{ color: "text.secondary" }}>
                {pending.workflows[0].description}
              </Typography>
            )}
            <Button variant="secondary" disabled={busy} onClick={() => setPending(null)}>
              Cancel
            </Button>
          </Stack>
        </Paper>
      )}

      {notice && (
        <Paper elevation={6} sx={{ position: "absolute", bottom: 16, left: 16, zIndex: 10, px: 2, py: 1 }}>
          <Stack direction="row" sx={{ alignItems: "center", gap: 1 }}>
            <Typography variant="body2">{notice}</Typography>
            <IconButton size="small" aria-label="Dismiss" onClick={() => setNotice("")}>
              <Icons.Close fontSize="small" />
            </IconButton>
          </Stack>
        </Paper>
      )}
    </Box>
  );
}

function rectOf(node: ObjectNode) {
  return { ...node.position, width: node.measured?.width ?? TILE_WIDTH, height: node.measured?.height ?? 200 };
}

type View = "chat" | "canvas" | "actions";

const VIEWS: { id: View; label: string; icon: typeof AutoAwesomeIcon }[] = [
  { id: "chat", label: "Chat", icon: AutoAwesomeIcon },
  { id: "canvas", label: "Canvas", icon: DashboardOutlinedIcon },
  { id: "actions", label: "Actions", icon: FormatListBulletedIcon },
];

function HomeNav({ view, setView, waiting }: { view: View; setView: (v: View) => void; waiting: boolean }) {
  return (
    <Stack
      direction="row"
      role="tablist"
      sx={{ ...glass, position: "absolute", top: INSET, left: INSET, zIndex: 6, gap: 1, p: 1, borderRadius: "12px" }}
    >
      {VIEWS.map(({ id, label, icon: Icon }) => {
        const active = view === id;
        return (
          <Box
            key={id}
            component="button"
            role="tab"
            aria-selected={active}
            onClick={() => setView(id)}
            sx={{
              display: "flex",
              alignItems: "center",
              gap: 0.5,
              height: 34,
              px: 2,
              border: 0,
              borderRadius: "8px",
              cursor: "pointer",
              bgcolor: active ? "#1c2738" : "transparent",
              color: active ? "#d3d8df" : "#a6adb6",
              font: "inherit",
              fontSize: 14,
              fontWeight: 600,
              lineHeight: "20px",
            }}
          >
            <Icon sx={{ fontSize: 14 }} />
            {label}
            {id === "actions" && waiting && (
              <Box sx={{ width: 6, height: 6, borderRadius: "50%", bgcolor: "error.main", alignSelf: "flex-start", mt: 0.5 }} />
            )}
          </Box>
        );
      })}
    </Stack>
  );
}

function CanvasHeader({
  title,
  onNew,
}: {
  title: string;
  onNew: () => void;
}) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const choose = (fn: () => void) => () => {
    fn();
    setAnchor(null);
  };
  return (
    <Stack
      direction="row"
      sx={{ ...glass, position: "absolute", top: INSET, right: INSET, zIndex: 6, gap: 2, p: 1, borderRadius: "8px", alignItems: "center" }}
    >
      <Typography
        noWrap
        sx={{ maxWidth: 400, px: 0.75, fontSize: 14, lineHeight: "20px", fontWeight: 700, color: "#d3d8df" }}
      >
        {title}
      </Typography>
      <IconButton size="small" aria-label="Canvas options" onClick={(e) => setAnchor(e.currentTarget)}>
        <MoreHorizIcon sx={{ fontSize: 20 }} />
      </IconButton>
      <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)}>
        <MenuItem onClick={choose(onNew)}>New conversation</MenuItem>
      </Menu>
    </Stack>
  );
}

export default function AssistantCanvas() {
  const { setOpen, canvasItems, messages, clear, setDraft } = useAssistant();
  const { data: allRuns = [] } = useRuns();
  const [view, setView] = useState<View>("chat");

  // The conversation is docked here; the side panel would show it twice.
  useEffect(() => setOpen(false), [setOpen]);

  const empty = !canvasItems.some((i) => i.kind === "object");
  const waiting = allRuns.some((r) => r.status === "awaiting_approval");
  const title = messages.find((m) => m.role === "user")?.content ?? "New conversation";
  const ask = useCallback(
    (object: CanvasObject) => {
      setDraft(`About the ${object.type} ${object.title} (${object.key}): `);
      setView("chat");
    },
    [setDraft],
  );
  const showChat = useCallback(() => setView("chat"), []);
  // Fit the canvas into what the floating panels leave visible.
  const fit = useMemo<FitViewOptions>(
    () => ({
      maxZoom: 1,
      padding: {
        top: `${INSET * 2 + NAV_HEIGHT}px`,
        left: `${view === "canvas" ? INSET * 2 : WINDOW_WIDTH + INSET * 3}px`,
        right: `${INSET * 2}px`,
        bottom: `${INSET * 5}px`,
      },
    }),
    [view],
  );

  return (
    <Box sx={{ position: "relative", height: "100%", minHeight: 0, overflow: "hidden" }}>
      <ReactFlowProvider>
        <Canvas fit={fit} onAsk={ask} onStarted={showChat} />
      </ReactFlowProvider>

      <HomeNav view={view} setView={setView} waiting={waiting} />
      <CanvasHeader title={title} onNew={clear} />

      {view !== "canvas" && (
        <Stack
          sx={{
            ...glass,
            position: "absolute",
            top: INSET * 2 + NAV_HEIGHT,
            left: INSET,
            bottom: INSET,
            width: WINDOW_WIDTH,
            zIndex: 6,
            borderRadius: "12px",
            overflow: "hidden",
          }}
        >
          <Stack direction="row" sx={{ alignItems: "center", gap: 1, height: 52, px: 1.5, flexShrink: 0 }}>
            <Typography sx={{ flex: 1, fontSize: 14, fontWeight: 700, color: "#d3d8df", pl: 0.5 }}>
              {view === "chat" ? "AI Assistant" : "Actions"}
            </Typography>
            <IconButton size="small" aria-label="Collapse" onClick={() => setView("canvas")}>
              <Icons.KeyboardArrowLeft fontSize="small" />
            </IconButton>
          </Stack>
          {view === "chat" ? (
            <>
              <Box sx={{ flex: 1, overflow: "auto", minHeight: 0 }}>
                <ChatThread compactObjects />
              </Box>
              <PromptBox />
            </>
          ) : (
            <Box sx={{ flex: 1, overflow: "auto", minHeight: 0 }}>
              <ActionsTab />
            </Box>
          )}
        </Stack>
      )}

      {empty && (
        <Stack
          sx={{
            position: "absolute",
            inset: 0,
            alignItems: "center",
            justifyContent: "center",
            gap: 1,
            textAlign: "center",
            px: 4,
            pl: view === "canvas" ? 4 : `${WINDOW_WIDTH + INSET * 2}px`,
            pointerEvents: "none",
          }}
        >
          <Typography variant="h6">Compose work here</Typography>
          <Typography variant="body2" sx={{ color: "text.secondary", maxWidth: 480 }}>
            Ask the assistant for contacts, companies, events or Gong flows, such as /bio, /events Thursday Night
            Football in Minnesota or /flows free trial. Its runs stay in the chat; add the results you want here. Then
            drop a contact on an event or a flow and an agent gets it done, asking for your approval first.
          </Typography>
        </Stack>
      )}
    </Box>
  );
}
