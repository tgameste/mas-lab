//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { useEffect, useMemo, useState } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  ReactFlow,
  ReactFlowProvider,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import AutoAwesomeIcon from "@mui/icons-material/AutoAwesome";
import { Box, Button, Stack, Typography } from "@open-ui-kit/core";

import { ChatThread, PromptBox, RunCard, useAssistant } from "@/components/Assistant";
import { useRuns, type WorkflowRun } from "@/components/Assistant/assistantApi";

const CARD_WIDTH = 460;
const GAP = 48;
const COLUMNS = 3;

type RunNode = Node<{ run: WorkflowRun }, "run">;

function RunNodeView({ data }: NodeProps<RunNode>) {
  return (
    <Box className="nodrag nowheel" sx={{ width: CARD_WIDTH, cursor: "default" }}>
      <RunCard run={data.run} />
    </Box>
  );
}

const nodeTypes = { run: RunNodeView };

/** Newest first, in columns; height is estimated from the step count so cards rarely overlap. */
export function layoutRuns(runs: WorkflowRun[]): RunNode[] {
  const heights = Array<number>(COLUMNS).fill(0);
  return runs.map((run) => {
    const column = heights.indexOf(Math.min(...heights));
    const y = heights[column];
    heights[column] += 140 + run.steps.length * 64 + (run.summary ? 160 : 0) + GAP;
    return {
      id: run.id,
      type: "run",
      position: { x: column * (CARD_WIDTH + GAP), y },
      data: { run },
      draggable: true,
    };
  });
}

function Canvas({ runs }: { runs: WorkflowRun[] }) {
  const nodes = useMemo(() => layoutRuns(runs), [runs]);
  return (
    <ReactFlow
      nodes={nodes}
      edges={[]}
      nodeTypes={nodeTypes}
      fitView
      fitViewOptions={{ maxZoom: 1, padding: 0.15 }}
      minZoom={0.2}
      maxZoom={1.5}
      proOptions={{ hideAttribution: true }}
      nodesConnectable={false}
      colorMode="dark"
    >
      <Background variant={BackgroundVariant.Dots} gap={22} size={1.2} />
      <Controls position="bottom-right" showInteractive={false} />
    </ReactFlow>
  );
}

export default function AssistantCanvas() {
  const { setOpen, sessionRuns } = useAssistant();
  const { data: allRuns = [] } = useRuns();
  const [scope, setScope] = useState<"thread" | "all">("thread");

  // The conversation is docked here; the side panel would show it twice.
  useEffect(() => setOpen(false), [setOpen]);

  const runs = scope === "thread" ? sessionRuns : allRuns;

  return (
    <Stack direction="row" sx={{ height: "100%", minHeight: 0 }}>
      <Stack sx={{ width: 420, flexShrink: 0, borderRight: 1, borderColor: "divider", minHeight: 0 }}>
        <Stack direction="row" sx={{ alignItems: "center", gap: 1, px: 2, py: 1.5, borderBottom: 1, borderColor: "divider" }}>
          <AutoAwesomeIcon sx={{ fontSize: 18, color: "info.main" }} />
          <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>
            AI Canvas
          </Typography>
        </Stack>
        <Box sx={{ flex: 1, overflow: "auto", minHeight: 0 }}>
          <ChatThread showRuns={false} />
        </Box>
        <PromptBox />
      </Stack>

      <Box sx={{ flex: 1, position: "relative", minWidth: 0 }}>
        <Stack direction="row" sx={{ position: "absolute", top: 12, right: 12, zIndex: 5, gap: 1 }}>
          <Button size="small" variant={scope === "thread" ? "primary" : "secondary"} onClick={() => setScope("thread")}>
            This conversation
          </Button>
          <Button size="small" variant={scope === "all" ? "primary" : "secondary"} onClick={() => setScope("all")}>
            All runs
          </Button>
        </Stack>
        {runs.length === 0 ? (
          <Stack sx={{ height: "100%", alignItems: "center", justifyContent: "center", gap: 1, textAlign: "center", px: 4 }}>
            <Typography variant="h6">Workflows you run appear here</Typography>
            <Typography variant="body2" sx={{ color: "text.secondary", maxWidth: 460 }}>
              Ask the assistant to do something, or type a command such as /review or /run. Each run shows its steps,
              waits here for your approval when it needs to run something, and ends with a summary.
            </Typography>
          </Stack>
        ) : (
          <ReactFlowProvider>
            <Canvas runs={runs} />
          </ReactFlowProvider>
        )}
      </Box>
    </Stack>
  );
}
