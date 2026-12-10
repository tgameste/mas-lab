//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { useState } from "react";
import BoltIcon from "@mui/icons-material/Bolt";
import { Box, Button, InputField, Spinner, Stack, Typography } from "@open-ui-kit/core";

import { useAssistant } from "./AssistantProvider";
import {
  ACTIVE_STATES,
  inputsToAsk,
  missingRequirements,
  useRuns,
  useWorkflows,
  type WorkflowSummary,
} from "./assistantApi";
import { RunCard } from "./RunCard";

const NEEDS: Record<string, string> = { library: "a library", app: "an open app" };

function SectionTitle({ children }: { children: string }) {
  return (
    <Stack direction="row" sx={{ alignItems: "center", gap: 0.75, mb: 1.5 }}>
      <BoltIcon sx={{ fontSize: 18, color: "info.main" }} />
      <Typography variant="overline" sx={{ fontWeight: 700, color: "info.main", letterSpacing: "0.08em" }}>
        {children}
      </Typography>
    </Stack>
  );
}

function WorkflowCard({ workflow }: { workflow: WorkflowSummary }) {
  const { context, runWorkflow, setDraft, setTab } = useAssistant();
  const [asking, setAsking] = useState(false);
  const [values, setValues] = useState<Record<string, string>>({});
  const [starting, setStarting] = useState(false);
  const missing = missingRequirements(workflow, context);
  const ask = inputsToAsk(workflow, context);
  const writes = workflow.steps.some((s) => s.writes);

  const start = async () => {
    setStarting(true);
    const run = await runWorkflow(workflow.name, values);
    setStarting(false);
    if (run) {
      setAsking(false);
      setValues({});
    }
  };

  return (
    <Box sx={{ border: 1, borderColor: "divider", borderRadius: 2, p: 2 }}>
      <Stack direction="row" sx={{ justifyContent: "space-between", gap: 1 }}>
        <Typography variant="subtitle1" sx={{ fontWeight: 700 }}>
          {workflow.title}
        </Typography>
        <Typography variant="body2" sx={{ color: "text.secondary", whiteSpace: "nowrap" }}>
          {workflow.steps.length} Steps
        </Typography>
      </Stack>
      <Typography variant="body2" sx={{ color: "text.secondary", mt: 0.5 }}>
        {workflow.description}
      </Typography>
      <Typography variant="caption" sx={{ display: "block", color: "text.secondary", mt: 1 }}>
        {workflow.command && <code>{workflow.command}</code>}
        {writes && " · asks before it runs anything"}
      </Typography>
      {missing.length > 0 && (
        <Typography variant="body2" sx={{ mt: 1.5, color: "text.secondary" }}>
          Needs {missing.map((m) => NEEDS[m]).join(" and ")}.
        </Typography>
      )}

      {asking && (
        <Stack sx={{ gap: 1, mt: 1.5 }}>
          {ask.map((input) => (
            <InputField
              key={input.name}
              size="small"
              label={input.name}
              placeholder={input.description}
              value={values[input.name] ?? ""}
              onChange={(e) => setValues((v) => ({ ...v, [input.name]: e.target.value }))}
            />
          ))}
        </Stack>
      )}

      <Stack direction="row" sx={{ gap: 1, mt: 1.5 }}>
        {asking ? (
          <>
            <Button
              size="small"
              variant="primary"
              disabled={starting || ask.some((i) => !values[i.name]?.trim())}
              onClick={start}
            >
              {starting ? "Starting…" : "Start"}
            </Button>
            <Button size="small" variant="outlined" onClick={() => setAsking(false)}>
              Back
            </Button>
          </>
        ) : (
          <>
            <Button
              size="small"
              variant="primary"
              disabled={missing.length > 0 || starting}
              onClick={() => (ask.length > 0 ? setAsking(true) : start())}
            >
              Run
            </Button>
            {workflow.command && (
              <Button
                size="small"
                variant="secondary"
                onClick={() => {
                  setDraft(`${workflow.command} `);
                  setTab("assistant");
                }}
              >
                Suggest this workflow
              </Button>
            )}
          </>
        )}
      </Stack>
    </Box>
  );
}

export function ActionsTab() {
  const { data: catalog, isLoading, error } = useWorkflows();
  const { data: runs = [] } = useRuns();
  const waiting = runs.filter((r) => r.status === "awaiting_approval");
  const recent = runs.filter((r) => r.status !== "awaiting_approval").slice(0, 5);

  return (
    <Stack sx={{ gap: 3, p: 2 }}>
      {waiting.length > 0 && (
        <Box>
          <SectionTitle>Waiting for you</SectionTitle>
          <Stack sx={{ gap: 1.5 }}>
            {waiting.map((run) => (
              <RunCard key={run.id} run={run} compact />
            ))}
          </Stack>
        </Box>
      )}

      <Box>
        <SectionTitle>Workflows</SectionTitle>
        <Typography variant="body2" sx={{ color: "text.secondary", mb: 2 }}>
          Workflows read the project, run apps and experiments, and write summaries. Steps that run something wait
          for your approval. Type a command like <code>/run</code> in the assistant, or ask in your own words.
        </Typography>
        {isLoading && <Spinner size={20} />}
        {error && (
          <Typography variant="body2" sx={{ color: "error.main" }}>
            {error instanceof Error ? error.message : String(error)}
          </Typography>
        )}
        <Stack sx={{ gap: 1.5 }}>
          {catalog?.workflows.map((w) => (
            <WorkflowCard key={w.name} workflow={w} />
          ))}
        </Stack>
        {catalog?.problems.map((p) => (
          <Typography key={p} variant="caption" sx={{ display: "block", color: "warning.main", mt: 1 }}>
            {p}
          </Typography>
        ))}
      </Box>

      {recent.length > 0 && (
        <Box>
          <SectionTitle>Recent runs</SectionTitle>
          <Stack sx={{ gap: 1.5 }}>
            {recent.map((run) => (
              <RunCard key={run.id} run={run} compact={!ACTIVE_STATES.includes(run.status)} />
            ))}
          </Stack>
        </Box>
      )}
    </Stack>
  );
}
