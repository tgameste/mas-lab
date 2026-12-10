//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useLocation, useNavigate, useParams } from "react-router";
import { useQueryClient } from "@tanstack/react-query";

import { parseScopeId, useScopeId } from "@/api/scope";
import {
  assistantKeys,
  fetchCanvas,
  fetchChatJob,
  parseSlashCommand,
  saveCanvas,
  startChat,
  startRun,
  useRuns,
  useWorkflows,
  type AssistantContextValue,
  type CanvasItem,
  type CanvasObject,
  type ChatTurn,
  type Drop,
  type WorkflowRun,
} from "./assistantApi";

export type AssistantTab = "assistant" | "actions";

export interface ThreadMessage {
  id: string;
  role: "user" | "assistant" | "error";
  content: string;
  at: string;
  runId?: string;
}

interface AssistantState {
  open: boolean;
  tab: AssistantTab;
  setOpen: (open: boolean) => void;
  setTab: (tab: AssistantTab) => void;
  context: AssistantContextValue;
  messages: ThreadMessage[];
  thinking: boolean;
  draft: string;
  setDraft: (text: string) => void;
  send: (text: string) => Promise<void>;
  runWorkflow: (name: string, inputs: Record<string, string>, drop?: Drop) => Promise<WorkflowRun | undefined>;
  sessionRuns: WorkflowRun[];
  clear: () => void;
  /** What this conversation placed on its canvas, saved on the server. */
  canvasItems: CanvasItem[];
  setCanvasItems: (update: (items: CanvasItem[]) => CanvasItem[]) => void;
  addToCanvas: (object: CanvasObject, at?: { x: number; y: number }) => void;
}

const OBJECT_COLUMN_X = -420;
const OBJECT_ROW_HEIGHT = 300;
const SAVE_DELAY_MS = 600;

const AssistantCtx = createContext<AssistantState | null>(null);

const STORAGE_KEY = "mas-lab:assistant";
const POLL_MS = 1_500;

interface Stored {
  sessionId: string;
  messages: ThreadMessage[];
}

function load(): Stored {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (raw) return JSON.parse(raw) as Stored;
  } catch {
    // sessionStorage may be unavailable
  }
  return { sessionId: `assistant:${crypto.randomUUID()}`, messages: [] };
}

const now = () => new Date().toISOString();
const message = (role: ThreadMessage["role"], content: string, runId?: string): ThreadMessage => ({
  id: crypto.randomUUID(),
  role,
  content,
  at: now(),
  runId,
});

function usePageContext(): AssistantContextValue {
  const scopeId = useScopeId();
  const params = useParams<{ id?: string }>();
  const location = useLocation();
  return useMemo(() => {
    const scope = scopeId ? parseScopeId(scopeId) : null;
    const library = scope?.kind === "library" ? scope.name : undefined;
    const app = /\/applications\/[^/]+/.test(location.pathname) ? params.id : undefined;
    return { library, app, page: location.pathname };
  }, [scopeId, params.id, location.pathname]);
}

export function AssistantProvider({ children }: { children: ReactNode }) {
  const initial = useRef(load());
  const [sessionId, setSessionId] = useState(initial.current.sessionId);
  const [messages, setMessages] = useState<ThreadMessage[]>(initial.current.messages);
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<AssistantTab>("assistant");
  const [thinking, setThinking] = useState(false);
  const [draft, setDraft] = useState("");
  const context = usePageContext();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { data: catalog } = useWorkflows();
  const { data: runs = [] } = useRuns();
  const followed = useRef(new Set<string>());

  useEffect(() => {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ sessionId, messages: messages.slice(-100) }));
    } catch {
      // ignore
    }
  }, [sessionId, messages]);

  const sessionRuns = useMemo(() => runs.filter((r) => r.session_id === sessionId), [runs, sessionId]);

  // A navigate step opens its screen once, and only for runs from this tab's thread.
  useEffect(() => {
    for (const run of sessionRuns) {
      for (const step of run.steps) {
        const key = `${run.id}:${step.id}`;
        if (step.kind !== "navigate" || step.status !== "completed" || followed.current.has(key)) continue;
        followed.current.add(key);
        const route = (step.output as { route?: string } | null)?.route;
        if (route && /^\/(?![/\\])/.test(route) && Date.parse(step.finished_at ?? "") > Date.now() - 60_000) {
          navigate(route);
        }
      }
    }
  }, [sessionRuns, navigate]);

  const [canvasItems, setItems] = useState<CanvasItem[]>([]);
  const canvasLoaded = useRef<string | null>(null);

  useEffect(() => {
    let live = true;
    canvasLoaded.current = null;
    setItems([]);
    fetchCanvas(sessionId)
      .then((data) => live && setItems(data.items))
      .catch(() => undefined)
      .finally(() => {
        if (live) canvasLoaded.current = sessionId;
      });
    return () => {
      live = false;
    };
  }, [sessionId]);

  useEffect(() => {
    if (canvasLoaded.current !== sessionId) return;
    const timer = setTimeout(() => {
      saveCanvas(sessionId, canvasItems).catch((err) =>
        setMessages((prev) => [...prev, message("error", `The canvas was not saved: ${err instanceof Error ? err.message : err}`)]),
      );
    }, SAVE_DELAY_MS);
    return () => clearTimeout(timer);
  }, [sessionId, canvasItems]);

  const setCanvasItems = useCallback((update: (items: CanvasItem[]) => CanvasItem[]) => setItems(update), []);

  const addToCanvas = useCallback((object: CanvasObject, at?: { x: number; y: number }) => {
    setItems((items) => {
      if (items.some((i) => i.id === object.key)) {
        return at ? items.map((i) => (i.id === object.key ? { ...i, object, ...at } : i)) : items;
      }
      const count = items.filter((i) => i.kind === "object").length;
      const place = at ?? { x: OBJECT_COLUMN_X - Math.floor(count / 6) * 400, y: (count % 6) * OBJECT_ROW_HEIGHT };
      return [...items, { id: object.key, kind: "object", object, ...place }];
    });
  }, []);

  const runWorkflow = useCallback(
    async (name: string, inputs: Record<string, string>, drop?: Drop) => {
      try {
        const run = await startRun({ workflow: name, inputs, context, session_id: sessionId, drop });
        setMessages((prev) => [...prev, message("assistant", `Started ${run.title}.`, run.id)]);
        await queryClient.invalidateQueries({ queryKey: assistantKeys.runs });
        return run;
      } catch (err) {
        setMessages((prev) => [...prev, message("error", err instanceof Error ? err.message : String(err))]);
        return undefined;
      }
    },
    [context, sessionId, queryClient],
  );

  const send = useCallback(
    async (text: string) => {
      const query = text.trim();
      if (!query || thinking) return;
      setDraft("");
      setMessages((prev) => [...prev, message("user", query)]);

      const slash = parseSlashCommand(query, catalog?.workflows ?? [], context);
      if (slash) {
        await runWorkflow(slash.workflow.name, slash.inputs);
        return;
      }

      const history: ChatTurn[] = messages
        .filter((m): m is ThreadMessage & { role: "user" | "assistant" } => m.role !== "error")
        .map((m) => ({ role: m.role, content: m.content }));
      setThinking(true);
      try {
        const job = await startChat({ message: query, session_id: sessionId, context, history });
        let result = await fetchChatJob(job.job_id);
        while (result.status === "pending" || result.status === "running") {
          await new Promise((r) => setTimeout(r, POLL_MS));
          result = await fetchChatJob(job.job_id);
        }
        if (result.status === "completed") {
          setMessages((prev) => [...prev, message("assistant", result.response?.trim() || "(no answer)")]);
        } else {
          const why = result.error_message || result.error || `The assistant ${result.status}.`;
          setMessages((prev) => [...prev, message("error", why)]);
        }
      } catch (err) {
        setMessages((prev) => [...prev, message("error", err instanceof Error ? err.message : String(err))]);
      } finally {
        setThinking(false);
        await queryClient.invalidateQueries({ queryKey: assistantKeys.runs });
      }
    },
    [thinking, catalog, context, messages, sessionId, runWorkflow, queryClient],
  );

  const clear = useCallback(() => {
    setMessages([]);
    setSessionId(`assistant:${crypto.randomUUID()}`);
  }, []);

  const value = useMemo<AssistantState>(
    () => ({
      open,
      tab,
      setOpen,
      setTab,
      context,
      messages,
      thinking,
      draft,
      setDraft,
      send,
      runWorkflow,
      sessionRuns,
      clear,
      canvasItems,
      setCanvasItems,
      addToCanvas,
    }),
    [
      open,
      tab,
      context,
      messages,
      thinking,
      draft,
      send,
      runWorkflow,
      sessionRuns,
      clear,
      canvasItems,
      setCanvasItems,
      addToCanvas,
    ],
  );

  return <AssistantCtx.Provider value={value}>{children}</AssistantCtx.Provider>;
}

export function useAssistant(): AssistantState {
  const ctx = useContext(AssistantCtx);
  if (!ctx) throw new Error("useAssistant must be used inside <AssistantProvider>");
  return ctx;
}
