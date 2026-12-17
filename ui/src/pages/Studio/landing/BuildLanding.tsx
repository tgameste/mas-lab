//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { Box, Button, Stack, Typography } from "@open-ui-kit/core";

import agentIcon from "@/assets/studio/icon-agent.svg";
import appIcon from "@/assets/studio/icon-app.svg";
import type { FlowKind } from "../draft/agentDraft";
import { GLASS, HeroHeading, STUDIO_TEXT } from "./visuals";

const CARDS: { kind: FlowKind; title: string; body: string; action: string; icon: string }[] = [
  {
    kind: "agent",
    title: "Agent",
    body: "Runs on demand or when triggered to monitor conditions, investigate issues, and automate work.",
    action: "Build agent",
    icon: agentIcon,
  },
  {
    kind: "app",
    title: "App",
    body: "Opens from the Apps menu to bring together dashboards, forms, visualizations, and guided workflows.",
    action: "Build app",
    icon: appIcon,
  },
];

export function BuildLanding({ onChoose }: { onChoose: (kind: FlowKind) => void }) {
  return (
    <Stack sx={{ gap: "24px", maxWidth: 760 }}>
      <HeroHeading lead="What would you like to" accent="build?" />
      <Stack direction={{ xs: "column", sm: "row" }} sx={{ gap: "12px" }}>
        {CARDS.map((card) => (
          <Stack
            key={card.kind}
            sx={{
              ...GLASS,
              width: { xs: "100%", sm: 368 },
              minHeight: 202,
              borderRadius: "16px",
              p: "16px",
              gap: "12px",
            }}
          >
            <Stack direction="row" sx={{ alignItems: "center", gap: "12px" }}>
              <Box
                sx={{
                  width: 44,
                  height: 44,
                  borderRadius: "16px",
                  background: "#0b1118",
                  border: "1px solid rgba(128, 173, 255, 0.1)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                }}
              >
                <Box component="img" src={card.icon} alt="" sx={{ width: 24, height: 24 }} />
              </Box>
              <Typography sx={{ fontSize: 24, lineHeight: "34px", fontWeight: 700, color: STUDIO_TEXT.strong }}>
                {card.title}
              </Typography>
            </Stack>
            <Typography sx={{ fontSize: 14, lineHeight: "20px", color: STUDIO_TEXT.medium, flex: 1 }}>
              {card.body}
            </Typography>
            <Stack direction="row" sx={{ justifyContent: "flex-end" }}>
              <Button variant="primary" onClick={() => onChoose(card.kind)}>
                {card.action}
              </Button>
            </Stack>
          </Stack>
        ))}
      </Stack>
    </Stack>
  );
}
