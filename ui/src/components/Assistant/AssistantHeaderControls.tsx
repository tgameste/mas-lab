//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { useEffect, useRef, useState } from "react";
import { Alert, Drawer } from "@mui/material";
import AutoAwesomeIcon from "@mui/icons-material/AutoAwesome";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import ErrorOutlineIcon from "@mui/icons-material/ErrorOutline";
import NotificationsNoneIcon from "@mui/icons-material/NotificationsNone";
import PanToolOutlinedIcon from "@mui/icons-material/PanToolOutlined";
import { Box, Button, IconButton, Icons, Stack, Tooltip, Typography } from "@open-ui-kit/core";
import { useQueryClient } from "@tanstack/react-query";

import { PANEL_WIDTH } from "./AssistantPanel";
import { useAssistant } from "./AssistantProvider";
import {
  assistantKeys,
  markNotificationsRead,
  useNotifications,
  type AssistantNotification,
} from "./assistantApi";
import { relativeTime } from "./RunCard";

function NoticeIcon({ status }: { status: AssistantNotification["status"] }) {
  if (status === "completed") return <CheckCircleIcon sx={{ fontSize: 18, color: "primary.main" }} />;
  if (status === "failed") return <ErrorOutlineIcon sx={{ fontSize: 18, color: "error.main" }} />;
  return <PanToolOutlinedIcon sx={{ fontSize: 18, color: "warning.main" }} />;
}

function headline(n: AssistantNotification): string {
  if (n.status === "completed") return `Your workflow is complete: ${n.title}`;
  if (n.status === "failed") return `Workflow failed: ${n.title}`;
  return `Approval needed: ${n.title}`;
}

const isToday = (iso: string) => new Date(iso).toDateString() === new Date().toDateString();

export function AssistantHeaderControls() {
  const { open, setOpen, setTab } = useAssistant();
  const { data: notices = [] } = useNotifications();
  const queryClient = useQueryClient();
  const [drawer, setDrawer] = useState(false);
  const [toast, setToast] = useState<AssistantNotification | null>(null);
  const seen = useRef<Set<string> | null>(null);
  const unread = notices.filter((n) => !n.read).length;

  // Toast only what changed after the page loaded.
  useEffect(() => {
    const keys = notices.map((n) => `${n.run_id}:${n.status}`);
    if (seen.current === null) {
      seen.current = new Set(keys);
      return;
    }
    const fresh = notices.find((n) => !n.read && !seen.current?.has(`${n.run_id}:${n.status}`));
    keys.forEach((k) => seen.current?.add(k));
    if (fresh) setToast(fresh);
  }, [notices]);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 8_000);
    return () => clearTimeout(timer);
  }, [toast]);

  const openRun = (n: AssistantNotification) => {
    setDrawer(false);
    setToast(null);
    setOpen(true);
    setTab(n.status === "awaiting_approval" ? "actions" : "assistant");
  };

  const openDrawer = async () => {
    setDrawer(true);
    if (unread > 0) {
      await markNotificationsRead();
      await queryClient.invalidateQueries({ queryKey: assistantKeys.notifications });
    }
  };

  const groups: [string, AssistantNotification[]][] = [
    ["Today", notices.filter((n) => isToday(n.at))],
    ["Earlier", notices.filter((n) => !isToday(n.at))],
  ];

  return (
    <Stack direction="row" sx={{ alignItems: "center", gap: 1 }}>
      <Button
        size="small"
        variant={open ? "primary" : "secondary"}
        onClick={() => setOpen(!open)}
        aria-pressed={open}
        startIcon={<AutoAwesomeIcon sx={{ fontSize: 16 }} />}
      >
        AI Assistant
      </Button>
      <Tooltip title="Notifications">
        <IconButton size="small" onClick={openDrawer} aria-label={`Notifications, ${unread} unread`}>
          <Box sx={{ position: "relative", display: "flex" }}>
            <NotificationsNoneIcon fontSize="small" />
            {unread > 0 && (
              <Box
                sx={{ position: "absolute", top: 0, right: 0, width: 8, height: 8, borderRadius: "50%", bgcolor: "error.main" }}
              />
            )}
          </Box>
        </IconButton>
      </Tooltip>

      <Drawer anchor="right" open={drawer} onClose={() => setDrawer(false)} PaperProps={{ sx: { width: 420 } }}>
        <Stack direction="row" sx={{ alignItems: "center", justifyContent: "space-between", px: 2.5, py: 2 }}>
          <Typography variant="h6">Notifications</Typography>
          <IconButton size="small" onClick={() => setDrawer(false)} aria-label="Close notifications">
            <Icons.Close fontSize="small" />
          </IconButton>
        </Stack>
        {notices.length === 0 && (
          <Typography variant="body2" sx={{ px: 2.5, color: "text.secondary" }}>
            Nothing yet. Workflow results and approvals show up here.
          </Typography>
        )}
        {groups.map(([label, items]) =>
          items.length === 0 ? null : (
            <Box key={label}>
              <Typography variant="body2" sx={{ px: 2.5, py: 1, color: "text.secondary", fontWeight: 600 }}>
                {label}
              </Typography>
              {items.map((n) => (
                <Box
                  key={`${n.run_id}:${n.status}`}
                  role="button"
                  tabIndex={0}
                  onClick={() => openRun(n)}
                  onKeyDown={(e) => e.key === "Enter" && openRun(n)}
                  sx={{
                    px: 2.5,
                    py: 1.5,
                    borderTop: 1,
                    borderColor: "divider",
                    cursor: "pointer",
                    bgcolor: n.read ? undefined : "action.hover",
                    "&:hover": { bgcolor: "action.selected" },
                  }}
                >
                  <Stack direction="row" sx={{ gap: 1.25 }}>
                    <Box sx={{ pt: 0.25 }}>
                      <NoticeIcon status={n.status} />
                    </Box>
                    <Box sx={{ flex: 1, minWidth: 0 }}>
                      <Stack direction="row" sx={{ justifyContent: "space-between", gap: 1 }}>
                        <Typography variant="body2" sx={{ fontWeight: 600 }}>
                          {headline(n)}
                        </Typography>
                        <Typography variant="caption" sx={{ color: "text.secondary", whiteSpace: "nowrap" }}>
                          {relativeTime(n.at)}
                        </Typography>
                      </Stack>
                      <Typography
                        variant="body2"
                        sx={{
                          color: "text.secondary",
                          display: "-webkit-box",
                          WebkitLineClamp: 3,
                          WebkitBoxOrient: "vertical",
                          overflow: "hidden",
                        }}
                      >
                        {n.message}
                      </Typography>
                    </Box>
                  </Stack>
                </Box>
              ))}
            </Box>
          ),
        )}
      </Drawer>

      {toast && (
        <Box sx={{ position: "fixed", bottom: 24, right: open ? PANEL_WIDTH + 16 : 72, zIndex: 1400, width: 420 }}>
          <Alert
            severity={toast.status === "failed" ? "error" : toast.status === "completed" ? "info" : "warning"}
            onClose={() => setToast(null)}
            onClick={() => openRun(toast)}
            sx={{ cursor: "pointer", boxShadow: 6 }}
          >
            <Typography variant="body2" sx={{ fontWeight: 600 }}>
              {headline(toast)}
            </Typography>
            <Typography variant="body2" sx={{ display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}>
              {toast.message}
            </Typography>
          </Alert>
        </Box>
      )}
    </Stack>
  );
}
