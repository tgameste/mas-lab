//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { ThemeMode, ThemeProvider } from "@open-ui-kit/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it } from "vitest";

import { dropEdges, layoutRuns } from "@/pages/AssistantCanvas/AssistantCanvas";
import { server } from "@/test/server";
import {
  dropHints,
  dropWorkflows,
  inputsToAsk,
  missingRequirements,
  OBJECT_MIME,
  tileWorkflows,
  parseSlashCommand,
  type CanvasObject,
  type WorkflowRun,
  type WorkflowSummary,
} from "./assistantApi";
import { ObjectTile, objectText } from "./ObjectTile";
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

const CONTACT: CanvasObject = {
  key: "contact/ann@example.com",
  type: "contact",
  id: "ann@example.com",
  title: "Ann Bee",
  subtitle: "VP Infrastructure",
  fields: {
    email: "ann@example.com",
    company: "Acme",
    location: "Minneapolis, MN",
    linkedin_url: "https://www.linkedin.com/in/ann-bee",
    identity_confidence: "HIGH",
    executive_bio: "Ann Bee leads infrastructure at Acme.",
  },
  source: { library: "contact-bio", tool: "generate-contact-bio" },
};

const EVENT: CanvasObject = {
  key: "event/tnf",
  type: "event",
  id: "tnf",
  title: "Thursday Night Football",
  subtitle: "U.S. Bank Stadium",
  fields: { city: "Minneapolis", state: "MN", seats_available: 8, face_value_usd: 650 },
  source: { library: "gtm-demo", tool: "find-events" },
};

const OFFER_TICKETS: WorkflowSummary = {
  ...RUN_APP,
  name: "offer-event-tickets",
  title: "Offer free event tickets",
  command: null,
  requires: [],
  inputs: [],
  library: "gtm-demo",
  accepts: { object: "contact", onto: "event" },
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

describe("objects", () => {
  it("finds the workflows a drop starts", () => {
    expect(dropWorkflows([RUN_APP, OFFER_TICKETS], CONTACT, EVENT).map((w) => w.name)).toEqual(["offer-event-tickets"]);
    expect(dropWorkflows([RUN_APP, OFFER_TICKETS], EVENT, CONTACT)).toEqual([]);
  });

  it("finds what a tile starts on its own and what it can be dropped on", () => {
    const eventsFor = { ...OFFER_TICKETS, name: "events-for-contact", title: "Find events", accepts: { object: "contact" } };
    const all = [RUN_APP, OFFER_TICKETS, eventsFor];
    expect(tileWorkflows(all, CONTACT).map((w) => w.name)).toEqual(["events-for-contact"]);
    expect(tileWorkflows(all, EVENT)).toEqual([]);
    expect(dropHints(all, CONTACT).map((h) => h.hint)).toEqual(["Drop it on an event"]);
    expect(dropHints(all, EVENT).map((h) => h.hint)).toEqual(["Drop a contact on it"]);
  });

  it("joins a run to the objects it was started with", () => {
    const dropped = run({ id: "r9", drop: { subject: CONTACT, target: EVENT } });
    const single = run({ id: "r3", drop: { subject: CONTACT } });
    const items = [{ id: CONTACT.key, kind: "object" as const, object: CONTACT, x: 0, y: 0 }];
    const edges = dropEdges([dropped, single, run(), run({ id: "r2", drop: {} })], items);
    expect(edges.map((e) => [e.source, e.target])).toEqual([
      [CONTACT.key, "r9"],
      [CONTACT.key, "r3"],
    ]);
  });

  it("renders a contact like a bio card and drags it as an object", () => {
    let added: CanvasObject | null = null;
    render(
      <ThemeProvider defaultMode={ThemeMode.Midnight}>
        <ObjectTile object={CONTACT} onAdd={(o) => (added = o)} />
      </ThemeProvider>,
    );
    expect(screen.getByText("Ann Bee")).toBeTruthy();
    expect(screen.getByText("VP Infrastructure · Acme")).toBeTruthy();
    expect(screen.getByText("Identity HIGH")).toBeTruthy();
    expect(screen.getByText("6 words")).toBeTruthy();
    expect(screen.getByRole("button", { name: "LinkedIn" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Add to canvas" }));
    expect(added).toBe(CONTACT);

    const data = new Map<string, string>();
    fireEvent.dragStart(screen.getByTestId(`object-${CONTACT.key}`), {
      dataTransfer: { setData: (k: string, v: string) => data.set(k, v), effectAllowed: "" },
    });
    expect(JSON.parse(data.get(OBJECT_MIME) ?? "{}").key).toBe(CONTACT.key);
  });

  it("copies an event with its facts", () => {
    const copied = objectText(EVENT);
    expect(copied).toContain("Thursday Night Football");
    expect(copied).toContain("Face value usd: $650");
  });

  it("shows the objects a run produced", () => {
    render(
      <ThemeProvider defaultMode={ThemeMode.Midnight}>
        <QueryClientProvider client={new QueryClient()}>
          <RunCard run={run({ status: "completed", objects: [EVENT] })} />
        </QueryClientProvider>
      </ThemeProvider>,
    );
    expect(screen.getByText("Thursday Night Football")).toBeTruthy();
    expect(screen.getByText(/Drag a tile onto another/)).toBeTruthy();
  });

  it("lists a run's objects as rows on the canvas and marks the placed ones", () => {
    const added: string[] = [];
    render(
      <ThemeProvider defaultMode={ThemeMode.Midnight}>
        <QueryClientProvider client={new QueryClient()}>
          <RunCard
            run={run({ status: "completed", objects: [EVENT, CONTACT] })}
            placed={new Set([CONTACT.key])}
            onAddObject={(o) => added.push(o.key)}
          />
        </QueryClientProvider>
      </ThemeProvider>,
    );
    expect(screen.queryByTestId(`object-${EVENT.key}`)).toBeNull();
    expect(screen.getByTestId(`row-${EVENT.key}`).getAttribute("draggable")).toBe("true");
    expect(screen.getByText("On the canvas")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Add to canvas" }));
    expect(added).toEqual([EVENT.key]);
  });
});
