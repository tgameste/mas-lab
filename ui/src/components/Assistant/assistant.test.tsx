//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { ThemeMode, ThemeProvider } from "@open-ui-kit/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it } from "vitest";

import { layoutRuns } from "@/pages/AssistantCanvas/AssistantCanvas";
import { server } from "@/test/server";
import {
  inputsToAsk,
  missingRequirements,
  parseSlashCommand,
  type WorkflowRun,
  type WorkflowSummary,
} from "./assistantApi";
import { RunCard } from "./RunCard";

afterEach(cleanup);

const RUN_APP: WorkflowSummary = {
  name: "run-app",
  title: "Run an app",
  description: "Run it",
  command: "/run",
  requires: ["library", "app"],
  inputs: [
    { name: "library", description: "", required: false, default: null },
    { name: "app", description: "", required: false, default: null },
    { name: "query", description: "The question", required: true, default: null },
  ],
  steps: [
    { id: "validate", title: "Validate", kind: "action", writes: false },
    { id: "run", title: "Run", kind: "action", writes: true },
  ],
  library: "assistant",
};

function run(overrides: Partial<WorkflowRun> = {}): WorkflowRun {
  return {
    id: "r1",
    workflow: "run-app",
    title: "Run an app",
    library: "assistant",
    adhoc: false,
    origin: "user",
    session_id: "s",
    inputs: { app: "qa" },
    context: {},
    status: "awaiting_approval",
    error: "",
    summary: "",
    steps: [
      {
        id: "validate",
        title: "Validate",
        kind: "action",
        action: "validate-app",
        writes: false,
        needs_approval: false,
        message: null,
        status: "completed",
        output: { valid: true },
        error: "",
        started_at: new Date().toISOString(),
        finished_at: new Date().toISOString(),
      },
      {
        id: "run",
        title: "Run the app",
        kind: "action",
        action: "run-app",
        writes: true,
        needs_approval: true,
        message: null,
        status: "awaiting_approval",
        output: null,
        error: "",
        started_at: null,
        finished_at: null,
      },
    ],
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
    read: false,
    ...overrides,
  };
}

describe("workflow helpers", () => {
  it("parses a slash command into the first input the page does not supply", () => {
    const parsed = parseSlashCommand("/run  What is MAS? ", [RUN_APP], { library: "samples", app: "qa" });
    expect(parsed?.workflow.name).toBe("run-app");
    expect(parsed?.inputs).toEqual({ query: "What is MAS?" });
    expect(parseSlashCommand("/nope hi", [RUN_APP], {})).toBeNull();
    expect(parseSlashCommand("what is /run", [RUN_APP], {})).toBeNull();
  });

  it("knows what a workflow still needs", () => {
    expect(missingRequirements(RUN_APP, { library: "samples" })).toEqual(["app"]);
    expect(inputsToAsk(RUN_APP, { library: "samples", app: "qa" }).map((i) => i.name)).toEqual(["query"]);
  });

  it("lays canvas cards out in columns without overlap in a column", () => {
    const nodes = layoutRuns([run({ id: "a" }), run({ id: "b" }), run({ id: "c" }), run({ id: "d" })]);
    expect(new Set(nodes.slice(0, 3).map((n) => n.position.x)).size).toBe(3);
    const fourth = nodes[3];
    const above = nodes.find((n) => n.position.x === fourth.position.x && n.id !== fourth.id);
    expect(fourth.position.y).toBeGreaterThan(above?.position.y ?? 0);
  });
});

describe("RunCard", () => {
  it("shows the waiting step and sends the approval", async () => {
    let approved = "";
    server.use(
      http.post("http://localhost:8090/api/assistant/runs/:id/approve", ({ params }) => {
        approved = String(params.id);
        return HttpResponse.json(run({ status: "running" }));
      }),
    );
    render(
      <ThemeProvider defaultMode={ThemeMode.Midnight}>
        <QueryClientProvider client={new QueryClient()}>
          <RunCard run={run()} />
        </QueryClientProvider>
      </ThemeProvider>,
    );
    expect(screen.getByText("Waiting for your approval")).toBeTruthy();
    expect(screen.getByText(/Completed just now/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(approved).toBe("r1"));
  });

  it("offers retry for a failed run and shows what happened", () => {
    render(
      <ThemeProvider defaultMode={ThemeMode.Midnight}>
        <QueryClientProvider client={new QueryClient()}>
          <RunCard run={run({ status: "failed", error: "step 'Run the app' failed: boom" })} />
        </QueryClientProvider>
      </ThemeProvider>,
    );
    expect(screen.getByRole("button", { name: "Retry" })).toBeTruthy();
    expect(screen.getByText("step 'Run the app' failed: boom")).toBeTruthy();
  });
});
