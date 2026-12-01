//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useNavigate, useParams } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import { parse } from "yaml";
import { Alert } from "@mui/material";
import {
  Box,
  Button,
  GeneralSize,
  IconButton,
  InputField,
  MenuItem,
  Spinner,
  Stack,
  Tag,
  Tooltip,
  Typography,
} from "@open-ui-kit/core";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import ErrorIcon from "@mui/icons-material/Error";
import WarningAmberIcon from "@mui/icons-material/WarningAmber";
import CloseIcon from "@mui/icons-material/Close";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";

import { CodeBlock } from "@/components";
import { createMasResource, pollJob, runMas, updateMasResource, type JobResponse } from "@/api/apiCalls";
import { useModelChoices, useSkillChoices, useToolChoices } from "@/api/choices";
import { fetchItems, useItems, validateInScope, type ItemGroup } from "@/api/items";
import { useScopeId } from "@/api/scope";
import { validateManifests } from "@/utils/manifestValidator";
import {
  GOVERNANCE_CONTROLS,
  PROTOCOL_SKILLS,
  allNeeds,
  cronFor,
  draftIssues,
  generateYamlMap,
  matchRef,
  slugId,
  type Available,
  type Cadence,
  type DraftAgent,
  type DraftIssue,
  type DraftSection,
  type GovernanceControl,
  type Protocol,
  type SpecDraft,
} from "../draft/agentDraft";
import { GLASS, STUDIO_ACCENT, STUDIO_TEXT } from "../landing/visuals";

type SectionId = DraftSection | "review";

const SECTIONS: { id: SectionId; label: string; hint: string; appOnly?: boolean }[] = [
  { id: "overview", label: "Overview", hint: "Name, purpose and intent" },
  { id: "agents", label: "Agents", hint: "Who does the work" },
  { id: "capabilities", label: "Capabilities", hint: "Model, tools and skills" },
  { id: "collaboration", label: "Collaboration", hint: "Cognition protocol", appOnly: true },
  { id: "governance", label: "Governance", hint: "Controls on tool calls" },
  { id: "trigger", label: "Trigger", hint: "When it runs" },
  { id: "review", label: "Review & create", hint: "Validate and save" },
];

const PANEL = { ...GLASS, borderRadius: "16px", p: "16px" } as const;

function nameTaken(groups: ItemGroup[] | undefined, name: string): boolean {
  return (groups ?? []).some((g) => g.name === name || g.items.some((item) => item.id === name));
}

function nameTakenMessage(name: string): string {
  return `An application named "${name}" already exists in this scope. Pick another name.`;
}

const TIMEZONES = [
  { value: "America/Los_Angeles", label: "Pacific" },
  { value: "America/New_York", label: "Eastern" },
  { value: "Europe/London", label: "UK" },
  { value: "Asia/Singapore", label: "Singapore" },
  { value: "UTC", label: "UTC" },
];

function StatusIcon({ issues }: { issues: DraftIssue[] }) {
  if (issues.some((i) => i.severity === "error")) return <ErrorIcon sx={{ fontSize: 18, color: "#ff7a7a" }} />;
  if (issues.length > 0) return <WarningAmberIcon sx={{ fontSize: 18, color: "#f5b85b" }} />;
  return <CheckCircleIcon sx={{ fontSize: 18, color: STUDIO_ACCENT.cyanBorder }} />;
}

function SectionTitle({ title, body }: { title: string; body: string }) {
  return (
    <Stack sx={{ gap: "4px", mb: "8px" }}>
      <Typography sx={{ fontSize: 20, fontWeight: 700, color: STUDIO_TEXT.strong }}>{title}</Typography>
      <Typography variant="body2" sx={{ color: STUDIO_TEXT.weak, lineHeight: 1.6 }}>
        {body}
      </Typography>
    </Stack>
  );
}

function IssueList({ issues }: { issues: DraftIssue[] }) {
  if (issues.length === 0) return null;
  return (
    <Stack sx={{ gap: "6px" }}>
      {issues.map((issue, index) => (
        <Alert key={index} severity={issue.severity} variant="outlined" sx={{ py: 0 }}>
          {issue.message}
        </Alert>
      ))}
    </Stack>
  );
}

function ChoiceCard({
  selected,
  title,
  body,
  onSelect,
  children,
}: {
  selected: boolean;
  title: string;
  body: string;
  onSelect: () => void;
  children?: ReactNode;
}) {
  return (
    <Box
      component="button"
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      sx={{
        ...GLASS,
        borderRadius: "12px",
        p: "14px",
        textAlign: "left",
        font: "inherit",
        cursor: "pointer",
        color: STUDIO_TEXT.medium,
        borderColor: selected ? STUDIO_ACCENT.cyanBorder : "#414a56",
        "&:hover": { borderColor: selected ? STUDIO_ACCENT.cyanBorder : "#6b7685" },
      }}
    >
      <Typography sx={{ fontWeight: 700, color: STUDIO_TEXT.strong }}>{title}</Typography>
      <Typography variant="body2" sx={{ color: STUDIO_TEXT.weak, mt: "4px", lineHeight: 1.6 }}>
        {body}
      </Typography>
      {children}
    </Box>
  );
}

function RefTag({ label, onRemove, missing }: { label: string; onRemove?: () => void; missing?: boolean }) {
  const color = missing ? "#f5b85b" : STUDIO_ACCENT.cyanBorder;
  return (
    <Tag
      size={GeneralSize.Small}
      sx={{ color, background: `${color}14`, border: `1px solid ${color}55`, gap: "4px" }}
    >
      {label}
      {onRemove && (
        <IconButton size="small" aria-label={`Remove ${label}`} onClick={onRemove} sx={{ p: 0, color }}>
          <CloseIcon sx={{ fontSize: 14 }} />
        </IconButton>
      )}
    </Tag>
  );
}

function AddRefSelect({
  label,
  options,
  onAdd,
}: {
  label: string;
  options: string[];
  onAdd: (ref: string) => void;
}) {
  return (
    <InputField
      select
      size="small"
      label={label}
      value=""
      onChange={(e) => e.target.value && onAdd(e.target.value)}
      sx={{ minWidth: 220 }}
      disabled={options.length === 0}
    >
      {options.map((ref) => (
        <MenuItem key={ref} value={ref}>
          {ref}
        </MenuItem>
      ))}
    </InputField>
  );
}

export function ShapeWorkspace({
  draft,
  onChange,
}: {
  draft: SpecDraft;
  onChange: (draft: SpecDraft) => void;
}) {
  const scopeId = useScopeId();
  const navigate = useNavigate();
  const { scopeType, scope } = useParams();
  const queryClient = useQueryClient();
  const { models, defaultModel } = useModelChoices();
  const { tools, isLoading: toolsLoading } = useToolChoices(scopeId);
  const { skills, isLoading: skillsLoading } = useSkillChoices(scopeId);

  const toolKey = tools.map((t) => t.ref).join("\n");
  const skillKey = skills.map((s) => s.ref).join("\n");
  const available: Available = useMemo(
    () => ({ tools: toolKey ? toolKey.split("\n") : [], skills: skillKey ? skillKey.split("\n") : [] }),
    [toolKey, skillKey],
  );

  const [section, setSection] = useState<SectionId>("overview");
  const [file, setFile] = useState("mas");
  const [serverErrors, setServerErrors] = useState<string[] | null>(null);
  const [validating, setValidating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [copied, setCopied] = useState(false);
  const [createdId, setCreatedId] = useState<string | null>(null);
  const [testQuery, setTestQuery] = useState(draft.sampleQuery);
  const [testRun, setTestRun] = useState<JobResponse | null>(null);
  const [testError, setTestError] = useState("");
  const [testElapsed, setTestElapsed] = useState(0);
  const testing = testRun?.status === "pending" || testRun?.status === "running";

  useEffect(() => {
    if (!testing) return;
    const started = Date.now();
    const timer = setInterval(() => setTestElapsed(Math.round((Date.now() - started) / 1000)), 1000);
    return () => clearInterval(timer);
  }, [testing]);

  useEffect(() => {
    if (!defaultModel || draft.agents.every((a) => a.model)) return;
    onChange({ ...draft, agents: draft.agents.map((a) => (a.model ? a : { ...a, model: defaultModel })) });
  }, [defaultModel, draft, onChange]);

  const yamlMap = useMemo(() => generateYamlMap(draft, available), [draft, available]);
  const { data: existingApps } = useItems(scopeId, "application");
  const issues = useMemo(() => {
    const found = draftIssues(draft, available);
    if (draft.name && draft.name !== createdId && nameTaken(existingApps, draft.name)) {
      found.unshift({ section: "overview", severity: "error", message: nameTakenMessage(draft.name) });
    }
    return found;
  }, [draft, available, existingApps, createdId]);
  const errors = issues.filter((i) => i.severity === "error");
  const visibleSections = SECTIONS.filter((s) => !s.appOnly || draft.kind === "app");
  const fileKeys = Object.keys(yamlMap);
  const activeFile = fileKeys.includes(file) ? file : "mas";

  useEffect(() => setServerErrors(null), [yamlMap]);

  const update = (patch: Partial<SpecDraft>) => onChange({ ...draft, ...patch });
  const updateAgent = (index: number, patch: Partial<DraftAgent>) =>
    update({ agents: draft.agents.map((a, i) => (i === index ? { ...a, ...patch } : a)) });

  const validate = async (): Promise<boolean> => {
    setValidating(true);
    try {
      const local = validateManifests(yamlMap).flatMap((ve) => ve.errors.map((e) => `${ve.manifest}: ${e}`));
      const remote = await Promise.all(
        Object.entries(yamlMap).map(async ([key, manifest]) => {
          const result = await validateInScope(scopeId, { manifest });
          return result.valid ? [] : [`${key}: ${result.stderr.trim()}`];
        }),
      );
      const taken =
        draft.name !== createdId && nameTaken(await fetchItems(scopeId, "application"), draft.name)
        ? [nameTakenMessage(draft.name)]
        : [];
      const all = [...taken, ...local, ...remote.flat()];
      setServerErrors(all);
      return all.length === 0;
    } catch (err) {
      setServerErrors([err instanceof Error ? err.message : "Validation failed."]);
      return false;
    } finally {
      setValidating(false);
    }
  };

  const create = async () => {
    setSaveError("");
    if (!(await validate())) return;
    setSaving(true);
    try {
      const agents: Record<string, string> = {};
      for (const [key, yaml] of Object.entries(yamlMap)) {
        if (key !== "mas") agents[key.replace("agent:", "")] = yaml;
      }
      const request = { library: scopeId, mas_name: draft.name, mas_yaml: yamlMap.mas, agents };
      const created = createdId
        ? (await updateMasResource({ ...request, old_mas_name: createdId }), { mas_name: draft.name })
        : await createMasResource(request);
      queryClient.resetQueries({ queryKey: ["apps", scopeId] });
      queryClient.invalidateQueries({ queryKey: [scopeId, "application"] });
      setCreatedId(created.mas_name);
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : "Could not create it in this scope.");
    } finally {
      setSaving(false);
    }
  };

  const runTest = async () => {
    if (!createdId || !testQuery.trim()) return;
    setTestError("");
    setTestElapsed(0);
    try {
      const { job_id } = await runMas({ library: scopeId, item: createdId, query: testQuery.trim() });
      let result = await pollJob(job_id);
      setTestRun(result);
      while (result.status === "pending" || result.status === "running") {
        await new Promise((r) => setTimeout(r, 1500));
        result = await pollJob(job_id);
        setTestRun(result);
      }
    } catch (err) {
      setTestRun(null);
      setTestError(err instanceof Error ? err.message : "The test run could not start.");
    }
  };

  const copyYaml = async () => {
    await navigator.clipboard.writeText(yamlMap[activeFile] ?? "");
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  const sectionIssues = (id: SectionId) => (id === "review" ? errors : issues.filter((i) => i.section === id));
  const capsLoading = toolsLoading || skillsLoading;

  const renderSection = () => {
    switch (section) {
      case "overview":
        return (
          <Stack sx={{ gap: "14px" }}>
            <SectionTitle
              title="Overview"
              body="The name becomes the application id. The intent is what the entry agent is told it is for."
            />
            <Box sx={{ ...PANEL, p: "12px", borderLeft: `3px solid ${STUDIO_ACCENT.violet}` }}>
              <Typography variant="caption" sx={{ color: STUDIO_TEXT.weak }}>
                Approved prompt
              </Typography>
              <Typography variant="body2" sx={{ color: STUDIO_TEXT.strong, lineHeight: 1.6 }}>
                {draft.prompt}
              </Typography>
            </Box>
            <InputField
              label="Name"
              value={draft.name}
              onChange={(e) => update({ name: e.target.value })}
              onBlur={() => update({ name: slugId(draft.name) })}
              disabled={!!createdId}
              helperText={createdId ? "Created; the name is now the application id." : undefined}
              fullWidth
            />
            <InputField
              label="Description"
              value={draft.description}
              onChange={(e) => update({ description: e.target.value })}
              fullWidth
            />
            <InputField
              label="Intent"
              value={draft.intent}
              onChange={(e) => update({ intent: e.target.value })}
              fullWidth
              multiline
              minRows={3}
            />
          </Stack>
        );

      case "agents":
        return (
          <Stack sx={{ gap: "14px" }}>
            <SectionTitle
              title="Agents"
              body={
                draft.kind === "app"
                  ? "One coordinator takes the request and delegates to the specialists. Each becomes its own Agent manifest."
                  : "A single agent. It is saved as a one-node application so it can be run and measured like any other."
              }
            />
            {draft.agents.map((agent, index) => (
              <Stack key={index} sx={{ ...PANEL, gap: "12px" }}>
                <Stack direction="row" sx={{ gap: "12px", alignItems: "center", flexWrap: "wrap" }}>
                  <InputField
                    size="small"
                    label="Agent id"
                    value={agent.id}
                    onChange={(e) => updateAgent(index, { id: e.target.value })}
                    onBlur={() => updateAgent(index, { id: slugId(agent.id) })}
                    sx={{ minWidth: 220 }}
                  />
                  {draft.kind === "app" && (
                    <InputField
                      select
                      size="small"
                      label="Role"
                      value={agent.role}
                      onChange={(e) => updateAgent(index, { role: e.target.value as DraftAgent["role"] })}
                      sx={{ minWidth: 160 }}
                    >
                      <MenuItem value="coordinator">Coordinator</MenuItem>
                      <MenuItem value="specialist">Specialist</MenuItem>
                    </InputField>
                  )}
                  <Box sx={{ flex: 1 }} />
                  {draft.kind === "app" && draft.agents.length > 1 && (
                    <Button
                      variant="outlined"
                      onClick={() => update({ agents: draft.agents.filter((_, i) => i !== index) })}
                    >
                      Remove
                    </Button>
                  )}
                </Stack>
                <InputField
                  size="small"
                  label="Description"
                  value={agent.description}
                  onChange={(e) => updateAgent(index, { description: e.target.value })}
                  fullWidth
                />
                <InputField
                  label="Instructions"
                  value={agent.instructions}
                  onChange={(e) => updateAgent(index, { instructions: e.target.value })}
                  fullWidth
                  multiline
                  minRows={3}
                />
              </Stack>
            ))}
            {draft.kind === "app" && (
              <Box>
                <Button
                  variant="outlined"
                  onClick={() =>
                    update({
                      agents: [
                        ...draft.agents,
                        {
                          id: `specialist-${draft.agents.length}`,
                          role: "specialist",
                          description: "",
                          instructions: "",
                          model: defaultModel,
                          temperature: 0.3,
                          tools: [],
                          skills: [],
                          needs: [],
                        },
                      ],
                    })
                  }
                >
                  Add specialist
                </Button>
              </Box>
            )}
          </Stack>
        );

      case "capabilities":
        return (
          <Stack sx={{ gap: "14px" }}>
            <SectionTitle
              title="Capabilities"
              body="Needs from the prompt are matched against the tools and skills this scope offers. Anything missing stays out of the manifest until you add it to the library."
            />
            {capsLoading && <Spinner />}
            {draft.agents.map((agent, index) => {
              const needs = allNeeds(draft, agent);
              const toolOptions = available.tools.filter((t) => !agent.tools.includes(t));
              const skillOptions = available.skills.filter((s) => !agent.skills.includes(s));
              return (
                <Stack key={index} sx={{ ...PANEL, gap: "12px" }}>
                  <Typography sx={{ fontWeight: 700, color: STUDIO_TEXT.strong }}>{agent.id}</Typography>
                  <Stack direction="row" sx={{ gap: "12px", flexWrap: "wrap" }}>
                    <InputField
                      select
                      size="small"
                      label="Model"
                      value={agent.model}
                      onChange={(e) => updateAgent(index, { model: e.target.value })}
                      sx={{ minWidth: 220 }}
                    >
                      {models.map((m) => (
                        <MenuItem key={m.id} value={m.id}>
                          {m.label || m.id}
                        </MenuItem>
                      ))}
                      {agent.model && !models.some((m) => m.id === agent.model) && (
                        <MenuItem value={agent.model}>{agent.model}</MenuItem>
                      )}
                    </InputField>
                    <InputField
                      size="small"
                      type="number"
                      label="Temperature"
                      value={agent.temperature}
                      onChange={(e) =>
                        updateAgent(index, { temperature: Math.min(2, Math.max(0, Number(e.target.value) || 0)) })
                      }
                      sx={{ width: 140 }}
                    />
                  </Stack>
                  {needs.length > 0 && (
                    <Stack sx={{ gap: "6px" }}>
                      <Typography variant="caption" sx={{ color: STUDIO_TEXT.weak }}>
                        From the prompt
                      </Typography>
                      {needs.map((need, i) => {
                        const ref = matchRef(need.kind === "tool" ? available.tools : available.skills, need.names);
                        return (
                          <Stack key={i} direction="row" sx={{ gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
                            {ref ? (
                              <CheckCircleIcon sx={{ fontSize: 16, color: STUDIO_ACCENT.cyanBorder }} />
                            ) : (
                              <WarningAmberIcon sx={{ fontSize: 16, color: "#f5b85b" }} />
                            )}
                            <Typography variant="body2" sx={{ color: STUDIO_TEXT.medium }}>
                              {need.label}
                            </Typography>
                            <RefTag label={ref ?? `missing ${need.kind}`} missing={!ref} />
                          </Stack>
                        );
                      })}
                    </Stack>
                  )}
                  <Stack direction="row" sx={{ gap: "6px", flexWrap: "wrap" }}>
                    {agent.tools.map((t) => (
                      <RefTag
                        key={t}
                        label={t}
                        onRemove={() => updateAgent(index, { tools: agent.tools.filter((x) => x !== t) })}
                      />
                    ))}
                    {agent.skills.map((s) => (
                      <RefTag
                        key={s}
                        label={s}
                        onRemove={() => updateAgent(index, { skills: agent.skills.filter((x) => x !== s) })}
                      />
                    ))}
                  </Stack>
                  <Stack direction="row" sx={{ gap: "12px", flexWrap: "wrap" }}>
                    <AddRefSelect
                      label="Add tool"
                      options={toolOptions}
                      onAdd={(ref) => updateAgent(index, { tools: [...agent.tools, ref] })}
                    />
                    <AddRefSelect
                      label="Add skill"
                      options={skillOptions}
                      onAdd={(ref) => updateAgent(index, { skills: [...agent.skills, ref] })}
                    />
                  </Stack>
                </Stack>
              );
            })}
          </Stack>
        );

      case "collaboration": {
        const options: { id: Protocol; title: string; body: string }[] = [
          {
            id: "none",
            title: "Delegation only",
            body: "The coordinator calls specialists one at a time and writes the answer itself.",
          },
          {
            id: "accord",
            title: "ACCORD",
            body: "Specialists answer independently, then the coordinator runs rounds until they converge on one answer. Needs two or more specialists.",
          },
          {
            id: "concord",
            title: "CONCORD",
            body: "Specialists negotiate a shared position, with conditions, before the coordinator reports it.",
          },
        ];
        return (
          <Stack sx={{ gap: "14px" }}>
            <SectionTitle
              title="Collaboration"
              body="Cognition protocols are skills: the coordinator gets the initiator, each specialist gets the receiver."
            />
            <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: "12px" }}>
              {options.map((option) => (
                <ChoiceCard
                  key={option.id}
                  selected={draft.protocol === option.id}
                  title={option.title}
                  body={option.body}
                  onSelect={() => update({ protocol: option.id })}
                >
                  {option.id !== "none" && (
                    <Stack direction="row" sx={{ gap: "6px", mt: "10px", flexWrap: "wrap" }}>
                      {(["initiator", "receiver"] as const).map((side) => {
                        const name = PROTOCOL_SKILLS[option.id as Exclude<Protocol, "none">][side];
                        const installed = !!matchRef(available.skills, [name]);
                        return <RefTag key={side} label={installed ? name : `${name} (not installed)`} missing={!installed} />;
                      })}
                    </Stack>
                  )}
                </ChoiceCard>
              ))}
            </Box>
          </Stack>
        );
      }

      case "governance":
        return (
          <Stack sx={{ gap: "14px" }}>
            <SectionTitle
              title="Governance"
              body="Pick the Control to attach when this runs. It is recorded with the application; apply it from the run or experiment that uses it."
            />
            <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", gap: "12px" }}>
              {(Object.keys(GOVERNANCE_CONTROLS) as GovernanceControl[]).map((id) => (
                <ChoiceCard
                  key={id}
                  selected={draft.governance === id}
                  title={GOVERNANCE_CONTROLS[id].label}
                  body={GOVERNANCE_CONTROLS[id].description}
                  onSelect={() => update({ governance: id })}
                >
                  {GOVERNANCE_CONTROLS[id].control && (
                    <Box sx={{ mt: "10px" }}>
                      <RefTag label={GOVERNANCE_CONTROLS[id].control ?? ""} />
                    </Box>
                  )}
                </ChoiceCard>
              ))}
            </Box>
          </Stack>
        );

      case "trigger":
        return (
          <Stack sx={{ gap: "14px" }}>
            <SectionTitle title="Trigger" body="Run it when someone asks, or on a schedule." />
            <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", gap: "12px" }}>
              <ChoiceCard
                selected={draft.trigger.mode === "on_demand"}
                title="On demand"
                body="Runs when a person or another system sends it a request."
                onSelect={() => update({ trigger: { ...draft.trigger, mode: "on_demand" } })}
              />
              <ChoiceCard
                selected={draft.trigger.mode === "schedule"}
                title="On a schedule"
                body="Runs at a fixed time and reports what it found."
                onSelect={() => update({ trigger: { ...draft.trigger, mode: "schedule" } })}
              />
            </Box>
            {draft.trigger.mode === "schedule" && (
              <Stack direction="row" sx={{ gap: "12px", flexWrap: "wrap", alignItems: "center" }}>
                <InputField
                  select
                  size="small"
                  label="Cadence"
                  value={draft.trigger.cadence}
                  onChange={(e) => update({ trigger: { ...draft.trigger, cadence: e.target.value as Cadence } })}
                  sx={{ minWidth: 150 }}
                >
                  <MenuItem value="daily">Every day</MenuItem>
                  <MenuItem value="weekdays">Weekdays</MenuItem>
                  <MenuItem value="hourly">Every hour</MenuItem>
                </InputField>
                <InputField
                  size="small"
                  type="time"
                  label="Time"
                  value={draft.trigger.time}
                  onChange={(e) => update({ trigger: { ...draft.trigger, time: e.target.value } })}
                  sx={{ width: 140 }}
                />
                <InputField
                  select
                  size="small"
                  label="Time zone"
                  value={draft.trigger.timezone}
                  onChange={(e) => update({ trigger: { ...draft.trigger, timezone: e.target.value } })}
                  sx={{ minWidth: 160 }}
                >
                  {TIMEZONES.map((tz) => (
                    <MenuItem key={tz.value} value={tz.value}>
                      {tz.label}
                    </MenuItem>
                  ))}
                </InputField>
                <RefTag label={`cron ${cronFor(draft.trigger)}`} />
              </Stack>
            )}
          </Stack>
        );

      case "review":
      default:
        return (
          <Stack sx={{ gap: "14px" }}>
            <SectionTitle
              title="Review & create"
              body="Validation runs the manifest schemas in the browser, then the scope's own validator. Create saves the application and opens it in the canvas."
            />
            {issues.length === 0 ? (
              <Alert severity="success" variant="outlined">
                The spec is complete.
              </Alert>
            ) : (
              <IssueList issues={issues} />
            )}
            {serverErrors && serverErrors.length === 0 && (
              <Alert severity="success" variant="outlined">
                Every manifest is valid in this scope.
              </Alert>
            )}
            {serverErrors && serverErrors.length > 0 && (
              <Alert severity="error" variant="outlined" sx={{ whiteSpace: "pre-wrap" }}>
                {serverErrors.join("\n")}
              </Alert>
            )}
            {saveError && (
              <Alert severity="error" variant="outlined" sx={{ whiteSpace: "pre-wrap" }}>
                {saveError}
              </Alert>
            )}
            <Stack direction="row" sx={{ gap: "12px", flexWrap: "wrap" }}>
              <Button variant="outlined" onClick={validate} disabled={validating || saving}>
                {validating ? "Validating…" : "Validate"}
              </Button>
              <Tooltip title={errors.length > 0 ? "Fix the errors first" : ""}>
                <span>
                  <Button variant="primary" onClick={create} disabled={errors.length > 0 || saving || validating}>
                    {saving
                      ? "Saving…"
                      : createdId
                        ? "Save changes"
                        : draft.kind === "agent"
                          ? "Create agent"
                          : "Create app"}
                  </Button>
                </span>
              </Tooltip>
              {createdId && (
                <Button
                  variant="outlined"
                  onClick={() => navigate(`/${scopeType}/${scope}/applications/${encodeURIComponent(createdId)}`)}
                >
                  Open in canvas
                </Button>
              )}
            </Stack>
            {createdId && (
              <Alert severity="success" variant="outlined">
                Saved as application "{createdId}". Changes you make here stay local until you save again.
              </Alert>
            )}

            <Stack sx={{ ...PANEL, gap: "12px", mt: "8px" }}>
              <Typography sx={{ fontWeight: 700, color: STUDIO_TEXT.strong }}>Test run</Typography>
              <Typography variant="body2" sx={{ color: STUDIO_TEXT.weak, lineHeight: 1.6 }}>
                {createdId
                  ? "Send one request to the saved application and read what it did. Missing tools are simply not offered to the agent, so the sample request carries its own data."
                  : "Create it first. A test run uses the saved application so every agent resolves."}
              </Typography>
              <InputField
                label="Request"
                value={testQuery}
                onChange={(e) => setTestQuery(e.target.value)}
                fullWidth
                multiline
                minRows={3}
                disabled={!createdId || testing}
              />
              <Stack direction="row" sx={{ gap: "12px", alignItems: "center" }}>
                <Button
                  variant="primary"
                  onClick={runTest}
                  disabled={!createdId || testing || !testQuery.trim()}
                >
                  {testing ? "Running…" : "Run test"}
                </Button>
                {testing && (
                  <Stack direction="row" sx={{ gap: "8px", alignItems: "center" }}>
                    <Spinner size={18} />
                    <Typography variant="caption" sx={{ color: STUDIO_TEXT.weak }}>
                      {testRun?.status} · {testElapsed}s
                    </Typography>
                  </Stack>
                )}
              </Stack>
              {testError && (
                <Alert severity="error" variant="outlined" sx={{ whiteSpace: "pre-wrap" }}>
                  {testError}
                </Alert>
              )}
              {testRun && !testing && (
                <Alert
                  severity={testRun.status === "completed" && testRun.exit_code === 0 ? "success" : "error"}
                  variant="outlined"
                >
                  {testRun.status === "completed" && testRun.exit_code === 0
                    ? "The run finished."
                    : `The run ended as ${testRun.status}${testRun.exit_code != null ? ` (exit ${testRun.exit_code})` : ""}.`}
                </Alert>
              )}
              {testRun && (testRun.stdout || testRun.response) && (
                <Box
                  component="pre"
                  sx={{
                    m: 0,
                    p: "12px",
                    maxHeight: 360,
                    overflow: "auto",
                    whiteSpace: "pre-wrap",
                    wordBreak: "break-word",
                    fontFamily: "monospace",
                    fontSize: 12,
                    lineHeight: 1.5,
                    color: STUDIO_TEXT.medium,
                    background: "rgba(0, 0, 0, 0.3)",
                    borderRadius: "8px",
                  }}
                >
                  {(testRun.response || testRun.stdout).trim()}
                </Box>
              )}
            </Stack>
          </Stack>
        );
    }
  };

  const currentIndex = visibleSections.findIndex((s) => s.id === section);
  const next = visibleSections[currentIndex + 1];

  return (
    <Box
      sx={{
        display: "grid",
        gridTemplateColumns: { xs: "1fr", lg: "240px minmax(0, 1fr) minmax(0, 0.9fr)" },
        gap: "16px",
        height: { lg: "100%" },
        minHeight: 0,
      }}
    >
      <Stack component="nav" aria-label="Spec sections" sx={{ ...PANEL, gap: "4px", alignSelf: "start" }}>
        {visibleSections.map((s, index) => {
          const active = s.id === section;
          return (
            <Stack
              key={s.id}
              direction="row"
              role="button"
              tabIndex={0}
              onClick={() => setSection(s.id)}
              onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && setSection(s.id)}
              sx={{
                gap: "10px",
                alignItems: "center",
                p: "8px 10px",
                borderRadius: "10px",
                cursor: "pointer",
                background: active ? "rgba(31, 146, 183, 0.16)" : "transparent",
                "&:hover": { background: active ? "rgba(31, 146, 183, 0.2)" : "rgba(255,255,255,0.04)" },
              }}
            >
              {s.id === "review" ? (
                <StatusIcon issues={errors} />
              ) : (
                <StatusIcon issues={sectionIssues(s.id)} />
              )}
              <Stack>
                <Typography sx={{ fontSize: 14, fontWeight: active ? 700 : 600, color: STUDIO_TEXT.strong }}>
                  {index + 1}. {s.label}
                </Typography>
                <Typography variant="caption" sx={{ color: STUDIO_TEXT.weak }}>
                  {s.hint}
                </Typography>
              </Stack>
            </Stack>
          );
        })}
      </Stack>

      <Stack sx={{ ...PANEL, gap: "16px", overflow: "auto", minHeight: 0 }}>
        {renderSection()}
        {section !== "review" && <IssueList issues={sectionIssues(section)} />}
        {next && (
          <Stack direction="row" sx={{ justifyContent: "flex-end", mt: "auto" }}>
            <Button variant="primary" onClick={() => setSection(next.id)}>
              Next: {next.label}
            </Button>
          </Stack>
        )}
      </Stack>

      <Stack sx={{ ...PANEL, gap: "10px", minHeight: 0, overflow: "hidden" }}>
        <Stack direction="row" sx={{ alignItems: "center", gap: "8px" }}>
          <Typography sx={{ fontWeight: 700, color: STUDIO_TEXT.strong, flex: 1 }}>Generated YAML</Typography>
          <Tooltip title={copied ? "Copied" : "Copy this file"}>
            <IconButton size="small" aria-label="Copy YAML" onClick={copyYaml} sx={{ color: STUDIO_TEXT.medium }}>
              <ContentCopyIcon sx={{ fontSize: 16 }} />
            </IconButton>
          </Tooltip>
        </Stack>
        <Stack direction="row" sx={{ gap: "6px", flexWrap: "wrap" }}>
          {fileKeys.map((key) => {
            const active = key === activeFile;
            const kindLabel = parse(yamlMap[key])?.kind ?? "";
            return (
              <Box
                key={key}
                component="button"
                type="button"
                onClick={() => setFile(key)}
                sx={{
                  font: "inherit",
                  fontSize: 12,
                  cursor: "pointer",
                  px: "10px",
                  py: "4px",
                  borderRadius: "1000px",
                  color: active ? "#0b1118" : STUDIO_TEXT.medium,
                  background: active ? STUDIO_ACCENT.cyanBorder : "transparent",
                  border: `1px solid ${active ? STUDIO_ACCENT.cyanBorder : "#414a56"}`,
                }}
              >
                {key === "mas" ? `${draft.name || "app"} · ${kindLabel}` : `${key.replace("agent:", "")} · ${kindLabel}`}
              </Box>
            );
          })}
        </Stack>
        <Box sx={{ flex: 1, minHeight: 0, overflow: "auto" }}>
          <CodeBlock code={yamlMap[activeFile] ?? ""} language="yaml" />
        </Box>
      </Stack>
    </Box>
  );
}
