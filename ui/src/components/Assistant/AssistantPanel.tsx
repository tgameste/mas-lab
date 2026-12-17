//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import AutoAwesomeIcon from "@mui/icons-material/AutoAwesome";
import BoltIcon from "@mui/icons-material/Bolt";
import DashboardOutlinedIcon from "@mui/icons-material/DashboardOutlined";
import { Box, IconButton, Icons, Stack, Tab, Tabs, Tooltip, Typography } from "@open-ui-kit/core";
import { useNavigate } from "react-router";

import { scopeHref, useScopeId } from "@/api/scope";
import { ActionsTab } from "./ActionsTab";
import { useAssistant } from "./AssistantProvider";
import { ASSISTANT_CANVAS_PATH, useRuns } from "./assistantApi";
import { ChatThread, PromptBox } from "./ChatThread";

export { ASSISTANT_CANVAS_PATH };
export const PANEL_WIDTH = 440;

export function AssistantPanel() {
  const { open, setOpen, tab, setTab, context, clear, messages } = useAssistant();
  const { data: runs = [] } = useRuns();
  const navigate = useNavigate();
  const scopeId = useScopeId();
  const waiting = runs.filter((r) => r.status === "awaiting_approval").length;

  if (!open) return null;

  return (
    <Stack
      sx={{
        width: PANEL_WIDTH,
        flexShrink: 0,
        borderLeft: 1,
        borderColor: "divider",
        bgcolor: "background.default",
        minHeight: 0,
      }}
      aria-label="AI Assistant"
    >
      <Stack direction="row" sx={{ alignItems: "center", gap: 1, px: 2, py: 1.25, borderBottom: 1, borderColor: "divider" }}>
        <Box sx={{ width: 8, height: 8, borderRadius: "50%", bgcolor: "info.main", flexShrink: 0 }} />
        <Typography variant="subtitle2" sx={{ fontWeight: 700, whiteSpace: "nowrap" }}>
          AI Assistant
        </Typography>
        {context.library && (
          <Typography
            variant="caption"
            sx={{ color: "info.light", fontFamily: "monospace", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
            title={context.app ? `${context.library}:${context.app}` : context.library}
          >
            {context.app ? `${context.library}:${context.app}` : context.library}
          </Typography>
        )}
        <Box sx={{ flex: 1 }} />
        {scopeId && (
          <Tooltip title="Open the AI Canvas">
            <IconButton size="small" onClick={() => navigate(scopeHref(scopeId, ASSISTANT_CANVAS_PATH))}>
              <DashboardOutlinedIcon fontSize="small" />
            </IconButton>
          </Tooltip>
        )}
        <Tooltip title="New conversation">
          <span>
            <IconButton size="small" onClick={clear} disabled={messages.length === 0}>
              <Icons.Delete fontSize="small" />
            </IconButton>
          </span>
        </Tooltip>
        <IconButton size="small" onClick={() => setOpen(false)} aria-label="Close the assistant">
          <Icons.Close fontSize="small" />
        </IconButton>
      </Stack>

      <Box sx={{ px: 1, borderBottom: 1, borderColor: "divider" }}>
        <Tabs value={tab === "assistant" ? 0 : 1} onChange={(_: unknown, v: number) => setTab(v === 0 ? "assistant" : "actions")}>
          <Tab
            id="assistant-tab-chat"
            label={
              <Stack direction="row" sx={{ alignItems: "center", gap: 0.5 }}>
                <AutoAwesomeIcon sx={{ fontSize: 16 }} /> Assistant
              </Stack>
            }
          />
          <Tab
            id="assistant-tab-actions"
            label={
              <Stack direction="row" sx={{ alignItems: "center", gap: 0.5 }}>
                <BoltIcon sx={{ fontSize: 16 }} /> Actions
                {waiting > 0 && (
                  <Box
                    component="span"
                    sx={{ ml: 0.5, px: 0.75, borderRadius: 8, fontSize: 11, bgcolor: "warning.main", color: "black" }}
                  >
                    {waiting}
                  </Box>
                )}
              </Stack>
            }
          />
        </Tabs>
      </Box>

      <Box sx={{ flex: 1, overflow: "auto", minHeight: 0 }}>{tab === "assistant" ? <ChatThread /> : <ActionsTab />}</Box>
      {tab === "assistant" && <PromptBox />}
    </Stack>
  );
}
