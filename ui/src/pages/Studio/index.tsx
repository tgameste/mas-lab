//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { useCallback, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { Box, Stack, Typography } from "@open-ui-kit/core";
import ArrowBackIcon from "@mui/icons-material/ArrowBack";

import { PageWithTitle } from "@/components";
import { useModelChoices } from "@/api/choices";
import type { FlowKind, SpecDraft } from "./draft/agentDraft";
import { blueprintById, defaultSlotValues, draftFromBlueprint, type Blueprint } from "./draft/blueprints";
import { BuildLanding } from "./landing/BuildLanding";
import { STUDIO_ACCENT, STUDIO_TEXT, StudioBackdrop, StudioFooter } from "./landing/visuals";
import { ManageJourney } from "./manage/ManageJourney";
import { ShapePrompt } from "./shape/ShapePrompt";
import { ShapeWorkspace } from "./shape/ShapeWorkspace";

type TopTab = "build" | "manage";

function TopTabs({ active, onSelect }: { active: TopTab; onSelect: (tab: TopTab) => void }) {
  return (
    <Stack direction="row" role="tablist" sx={{ gap: "24px", mt: "8px" }}>
      {(["build", "manage"] as const).map((tab) => {
        const selected = tab === active;
        return (
          <Box
            key={tab}
            component="button"
            type="button"
            role="tab"
            aria-selected={selected}
            onClick={() => onSelect(tab)}
            sx={{
              font: "inherit",
              fontSize: 14,
              fontWeight: 600,
              background: "none",
              border: "none",
              cursor: "pointer",
              px: 0,
              pb: "6px",
              color: selected ? STUDIO_TEXT.strong : STUDIO_TEXT.weak,
              borderBottom: `3px solid ${selected ? STUDIO_ACCENT.tabActive : "transparent"}`,
            }}
          >
            {tab === "build" ? "Build" : "Manage"}
          </Box>
        );
      })}
    </Stack>
  );
}

function asFlow(value: string | null): FlowKind | null {
  return value === "agent" || value === "app" ? value : null;
}

const Studio = () => {
  const navigate = useNavigate();
  const { scopeType, scope } = useParams();
  const [params, setParams] = useSearchParams();
  const { defaultModel } = useModelChoices();

  const tab: TopTab = params.get("tab") === "manage" ? "manage" : "build";
  const flow = asFlow(params.get("flow"));
  const selected = blueprintById(params.get("bp"));
  const [slotValues, setSlotValues] = useState<Record<string, string>>(() =>
    selected ? defaultSlotValues(selected) : {},
  );
  const [draft, setDraft] = useState<SpecDraft | null>(null);
  const shaping = params.get("step") === "shape" && draft !== null && flow !== null;

  const go = useCallback(
    (seg: string) => {
      if (!scopeType || !scope) return;
      navigate(`/${scopeType}/${scope}/${seg}`);
    },
    [navigate, scopeType, scope],
  );

  const setQuery = (next: Record<string, string | null>) => {
    const merged = new URLSearchParams(params);
    for (const [key, value] of Object.entries(next)) {
      if (value === null) merged.delete(key);
      else merged.set(key, value);
    }
    setParams(merged);
  };

  const selectBlueprint = (bp: Blueprint) => {
    setSlotValues(defaultSlotValues(bp));
    setQuery({ bp: bp.id });
  };

  const build = () => {
    if (!selected) return;
    setDraft(draftFromBlueprint(selected, slotValues, defaultModel));
    setQuery({ step: "shape" });
  };

  const back = () => {
    if (shaping) setQuery({ step: null });
    else setQuery({ flow: null, bp: null, step: null });
  };

  const title = flow ? (
    <Stack sx={{ gap: "2px", position: "relative", zIndex: 1 }}>
      <Box
        component="button"
        type="button"
        onClick={back}
        sx={{
          font: "inherit",
          background: "none",
          border: "none",
          p: 0,
          cursor: "pointer",
          alignSelf: "flex-start",
          color: STUDIO_TEXT.medium,
          fontSize: 13,
          display: "inline-flex",
          alignItems: "center",
          gap: "4px",
          "&:hover": { color: STUDIO_TEXT.strong },
        }}
      >
        <ArrowBackIcon sx={{ fontSize: 14 }} /> Back
      </Box>
      <Typography variant="h5" sx={{ color: STUDIO_TEXT.strong, fontWeight: 700 }}>
        {flow === "agent" ? "New Agent" : "New App"}
        {shaping && draft?.name ? ` · ${draft.name}` : ""}
      </Typography>
    </Stack>
  ) : (
    <Stack sx={{ position: "relative", zIndex: 1 }}>
      <Typography variant="h5" sx={{ color: STUDIO_TEXT.strong, fontWeight: 700 }}>
        Studio
      </Typography>
      <TopTabs active={tab} onSelect={(next) => setQuery({ tab: next === "build" ? null : next })} />
    </Stack>
  );

  const body = () => {
    if (tab === "manage" && !flow) return <ManageJourney go={go} />;
    if (shaping && draft) return <ShapeWorkspace draft={draft} onChange={setDraft} />;
    return (
      <Stack sx={{ minHeight: "100%", justifyContent: "space-between" }}>
        <Stack sx={{ flex: 1, justifyContent: "center", py: "32px" }}>
          {flow ? (
            <ShapePrompt
              kind={flow}
              selected={selected?.kind === flow ? selected : undefined}
              slotValues={slotValues}
              onSelect={selectBlueprint}
              onSlotChange={(id, value) => setSlotValues((prev) => ({ ...prev, [id]: value }))}
              onBuild={build}
            />
          ) : (
            <BuildLanding onChoose={(kind) => setQuery({ flow: kind, bp: null, step: null })} />
          )}
        </Stack>
        <StudioFooter />
      </Stack>
    );
  };

  const immersive = tab === "build" || flow !== null;

  return (
    <Box sx={{ position: "relative", height: "100%", background: "#090c10", isolation: "isolate" }}>
      {immersive && <StudioBackdrop sphere={!shaping} />}
      <PageWithTitle
        title={title}
        sx={{ position: "relative", zIndex: 1, background: "transparent", pb: immersive && !shaping ? 0 : "32px" }}
      >
        <Box sx={{ position: "absolute", inset: 0, overflow: "auto" }}>{body()}</Box>
      </PageWithTitle>
    </Box>
  );
};

export default Studio;
