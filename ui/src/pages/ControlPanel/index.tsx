//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { useMemo, useState, type ChangeEvent } from "react";
import { useLocation, useSearchParams } from "react-router";
import { useScopeId } from "@/api/scope";
import { useDeleteRun, useRun, useRuns } from "@/api/runs";
import { PageWithTitle, CodeBlock, TabPanel } from "@/components";
import { useRuntimeRunners } from "@/api/apiCalls";
import { apiJson } from "@/api/client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Switch, TextField } from "@mui/material";
import { useScopeConfig } from "@/api/scopes";
import {
  Box,
  Button,
  MenuItem,
  Select,
  type SelectChangeEvent,
  Spinner,
  Stack,
  Tab,
  Tabs,
  Typography,
  useTheme,
} from "@open-ui-kit/core";

const TAB_KEYS = ["infra", "flavours", "workspace", "directory", "keys"] as const;
type TabKey = (typeof TAB_KEYS)[number];

const TAB_LABELS: Record<TabKey, string> = {
  infra: "Infra",
  flavours: "Flavours",
  workspace: "Workspace",
  directory: "Directory",
  keys: "API Keys",
};

interface ApiKeyRow {
  name: string;
  purpose: string;
  configured: boolean;
}

interface DirectorySkill {
  id: number | null;
  name: string | null;
}

interface DirectoryLocator {
  type: string | null;
  urls: string[];
}

interface DirectoryMetadata {
  schema_version: string | null;
  authors: string[];
  created_at: string | null;
  skills: DirectorySkill[];
  locators: DirectoryLocator[];
}

interface DirectoryRecord {
  name: string;
  version: string | null;
  description: string | null;
  identifier: string | null;
  tags: string[];
  enabled: boolean;
  metadata: DirectoryMetadata;
}

interface DirectoryRecords {
  available: boolean;
  detail: string | null;
  total?: number;
  records: DirectoryRecord[];
}

const metaLine = (label: string, value: string | null | undefined) =>
  value ? (
    <Typography key={label} variant="body2" sx={{ mt: 0.5 }}>
      <Box component="span" sx={{ color: "text.secondary" }}>
        {label}
      </Box>{" "}
      {value}
    </Typography>
  ) : null;

const DirectoryTab = () => {
  const queryClient = useQueryClient();
  const { data, isLoading, isError } = useQuery({
    queryKey: ["directory-records"],
    queryFn: () => apiJson<DirectoryRecords>("/api/directory/records"),
  });
  const [query, setQuery] = useState("");
  const [openId, setOpenId] = useState<string | null>(null);
  const enableRecord = useMutation({
    mutationFn: (record: { identifier: string; enabled: boolean }) =>
      apiJson("/api/directory/enabled", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(record),
      }),
    onMutate: async (next) => {
      await queryClient.cancelQueries({ queryKey: ["directory-records"] });
      const previous = queryClient.getQueryData<DirectoryRecords>(["directory-records"]);
      queryClient.setQueryData<DirectoryRecords>(["directory-records"], (current) => {
        if (!current) return current;
        return {
          ...current,
          records: current.records.map((row) =>
            row.identifier === next.identifier ? { ...row, enabled: next.enabled } : row,
          ),
        };
      });
      return { previous };
    },
    onError: (_error, _next, context) => {
      if (context?.previous) {
        queryClient.setQueryData(["directory-records"], context.previous);
      }
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ["directory-records"] });
    },
  });
  const records = data?.records ?? [];
  const shown = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return records;
    return records.filter((record) =>
      [record.name, record.description, record.identifier, ...(record.tags ?? [])]
        .filter(Boolean)
        .join(" ")
        .toLowerCase()
        .includes(needle),
    );
  }, [query, records]);

  if (isLoading) {
    return (
      <Box sx={{ display: "flex", justifyContent: "center", mt: 4 }}>
        <Spinner />
      </Box>
    );
  }
  if (isError || !data?.available) {
    return (
      <Typography variant="body2" sx={{ color: "text.secondary", mt: 4 }}>
        {data?.detail || "The AGNTCY Directory is not reachable."}
      </Typography>
    );
  }
  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 2, mt: 2 }}>
      <Typography variant="body2">
        {data.total ?? records.length} records in the AGNTCY Directory
      </Typography>
      <input
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        placeholder="Search records"
        aria-label="Search directory records"
        style={{ maxWidth: 420, padding: "8px 10px" }}
      />
      {shown.length === 0 ? (
        <Typography variant="body2" color="text.secondary">
          No records match.
        </Typography>
      ) : (
        shown.map((record) => {
          const id = record.identifier || record.name;
          const open = openId === id;
          const meta = record.metadata;
          return (
            <Box
              key={id}
              sx={{ border: "1px solid", borderColor: "divider", borderRadius: 1, p: 1.5 }}
            >
              <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
                <Box
                  role="button"
                  tabIndex={0}
                  aria-expanded={open}
                  onClick={() => setOpenId(open ? null : id)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      setOpenId(open ? null : id);
                    }
                  }}
                  sx={{ flex: 1, cursor: "pointer" }}
                >
                  <Typography variant="subtitle2">
                    {record.name}
                    {record.version ? ` · ${record.version}` : ""}
                  </Typography>
                  {record.description && !open && (
                    <Typography variant="body2" sx={{ mt: 0.5 }}>
                      {record.description}
                    </Typography>
                  )}
                </Box>
                <Typography variant="caption" color="text.secondary">
                  {record.enabled ? "Enabled" : "Off"}
                </Typography>
                <Switch
                  checked={record.enabled}
                  disabled={!record.identifier || enableRecord.isPending}
                  inputProps={{ "aria-label": `Enable ${record.name}` }}
                  onChange={(event) => {
                    if (!record.identifier) return;
                    enableRecord.mutate({
                      identifier: record.identifier,
                      enabled: event.target.checked,
                    });
                  }}
                />
              </Box>
              {open && (
                <Box sx={{ mt: 1.5 }}>
                  {record.description && (
                    <Typography variant="body2">{record.description}</Typography>
                  )}
                  {metaLine("Schema", meta?.schema_version)}
                  {metaLine("Authors", meta?.authors?.join(", "))}
                  {metaLine("Created", meta?.created_at)}
                  {metaLine("Identifier", record.identifier)}
                  {(meta?.skills ?? []).map((skill) =>
                    metaLine(
                      "Skill",
                      [skill.name, skill.id != null ? String(skill.id) : null]
                        .filter(Boolean)
                        .join(" · "),
                    ),
                  )}
                  {(meta?.locators ?? []).map((locator) =>
                    metaLine(
                      "Locator",
                      [locator.type, ...(locator.urls ?? [])].filter(Boolean).join(" "),
                    ),
                  )}
                  {(record.tags ?? []).length > 0 &&
                    metaLine("Tags", record.tags.join(", "))}
                </Box>
              )}
            </Box>
          );
        })
      )}
    </Box>
  );
};

function ApiKeysTab() {
  const queryClient = useQueryClient();
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState<string | null>(null);
  const keys = useQuery({
    queryKey: ["api-keys"],
    queryFn: () => apiJson<{ keys: ApiKeyRow[] }>("/api/settings/api-keys"),
  });
  const save = useMutation({
    mutationFn: (body: { name: string; value: string }) =>
      apiJson("/api/settings/api-keys", { method: "PUT", body: JSON.stringify(body) }),
    onSuccess: (_data, variables) => {
      setDrafts((current) => ({ ...current, [variables.name]: "" }));
      setSaved(variables.name);
      void queryClient.invalidateQueries({ queryKey: ["api-keys"] });
    },
  });

  if (keys.isLoading) return <Spinner />;
  if (keys.isError || !keys.data) {
    return (
      <Typography variant="body2" sx={{ mt: 2 }}>
        API key settings are not reachable.
      </Typography>
    );
  }

  const saveError = save.isError
    ? save.error instanceof Error
      ? save.error.message
      : "The key could not be stored."
    : null;

  return (
    <Stack spacing={2} sx={{ mt: 2, maxWidth: 720 }}>
      {saveError && (
        <Typography
          variant="body2"
          sx={{
            color: "error.main",
            position: "sticky",
            top: 0,
            zIndex: 1,
            bgcolor: "background.paper",
            py: 1,
          }}
        >
          {save.variables?.name ? `${save.variables.name}: ` : ""}
          {saveError}
        </Typography>
      )}
      <Typography variant="body2" sx={{ color: "text.secondary" }}>
        A stored key is never shown again. Paste a new value to replace it. The assistant
        needs the openai key before it can describe a project. After saving, retry the
        assistant. The store lives on the lab data volume, so a pod restart clears it.
      </Typography>
      {keys.data.keys.map((row) => (
        <Stack key={row.name} spacing={1} sx={{ pb: 2, borderBottom: 1, borderColor: "divider" }}>
          <Stack direction="row" spacing={1} alignItems="baseline">
            <Typography variant="subtitle2">{row.name}</Typography>
            <Typography variant="caption" sx={{ color: row.configured ? "success.main" : "warning.main" }}>
              {row.configured ? "Set" : "Missing"}
            </Typography>
          </Stack>
          <Typography variant="body2" sx={{ color: "text.secondary" }}>
            {row.purpose}
          </Typography>
          <Stack direction="row" spacing={1} alignItems="center">
            <TextField
              size="small"
              type="password"
              placeholder="Paste a key"
              value={drafts[row.name] ?? ""}
              onChange={(event: ChangeEvent<HTMLInputElement>) => {
                setSaved(null);
                setDrafts((current) => ({ ...current, [row.name]: event.target.value }));
              }}
              autoComplete="off"
              sx={{ flex: 1 }}
            />
            <Button
              size="small"
              variant="gradient"
              disabled={!drafts[row.name] || save.isPending}
              onClick={() => save.mutate({ name: row.name, value: drafts[row.name] ?? "" })}
            >
              Save
            </Button>
          </Stack>
          {saved === row.name && (
            <Typography variant="caption" sx={{ color: "success.main" }}>
              Stored. The value is not displayed.
            </Typography>
          )}
        </Stack>
      ))}
    </Stack>
  );
}

const ControlPanel = () => {
  const theme = useTheme();
  const location = useLocation();
  const library = useScopeId();
  void location;

  const { data: configFiles, isLoading } = useScopeConfig(library);
  const { data: runs = [] } = useRuns();
  const deleteRun = useDeleteRun();
  const { data: runtimeRunners } = useRuntimeRunners();
  const [selectedRunId, setSelectedRunId] = useState("");
  const { data: selectedRun } = useRun(selectedRunId);
  const [searchParams] = useSearchParams();
  const requested = TAB_KEYS.indexOf(searchParams.get("tab") as TabKey);
  const [activeTab, setActiveTab] = useState(requested >= 0 ? requested : 0);
  const [selectedFiles, setSelectedFiles] = useState<Record<TabKey, string>>(
    {} as Record<TabKey, string>,
  );

  const handleTabChange = (_: React.SyntheticEvent, newValue: number) => {
    setActiveTab(newValue);
  };

  const getFilesForTab = (tab: TabKey): Record<string, string> => {
    if (!configFiles) return {};
    return configFiles[tab] ?? {};
  };

  const getSelectedFile = (tab: TabKey): string => {
    const files = getFilesForTab(tab);
    const fileNames = Object.keys(files);
    if (fileNames.length === 0) return "";
    return selectedFiles[tab] ?? fileNames[0];
  };

  const handleFileChange = (tab: TabKey, event: SelectChangeEvent<string>) => {
    setSelectedFiles((prev) => ({ ...prev, [tab]: event.target.value }));
  };

  if (isLoading) {
    return (
      <PageWithTitle title="Control Panel">
        <Box
          sx={{
            display: "flex",
            justifyContent: "center",
            alignItems: "center",
            flex: 1,
          }}
        >
          <Spinner />
        </Box>
      </PageWithTitle>
    );
  }

  return (
    <PageWithTitle
      title={
        <Typography
          variant={"h5"}
          sx={{ color: theme.palette.vars.interactivePrimaryDefaultDefault }}
        >
          Control Panel
        </Typography>
      }
    >
      <Box
        sx={{ display: "flex", flexDirection: "column", flex: 1, minHeight: 0 }}
      >
        {runtimeRunners && runtimeRunners.length > 0 && (
          <Typography variant="body2" sx={{ mb: 1, opacity: 0.85 }}>
            Runtime runners: {runtimeRunners.map((r) => r.id).join(", ")}
          </Typography>
        )}
        <Box sx={{ mb: 2 }}>
          <Typography variant="subtitle2" sx={{ mb: 1 }}>
            Runs
          </Typography>
          {runs.length === 0 ? (
            <Typography variant="body2" color="text.secondary">
              No runs yet.
            </Typography>
          ) : (
            runs.map((run) => (
              <Stack
                key={run.id}
                direction="row"
                spacing={2}
                sx={{ mb: 0.5 }}
                alignItems="center"
              >
                <Button
                  size="small"
                  variant="gradient"
                  onClick={() => setSelectedRunId(run.id)}
                >
                  {run.item} · {run.status}
                  {run.request_summary?.source
                    ? ` · ${run.request_summary.source}`
                    : ""}
                </Button>
                <Button
                  size="small"
                  variant="gradient"
                  onClick={() => deleteRun.mutate(run.id)}
                >
                  Delete
                </Button>
              </Stack>
            ))
          )}
          {selectedRun && (
            <Box sx={{ mt: 1, mb: 2 }}>
              <Typography variant="caption" color="text.secondary">
                {selectedRun.scope} / {selectedRun.item} · {selectedRun.status}
              </Typography>
              <CodeBlock
                code={selectedRun.log || "(no output yet)"}
                language="text"
              />
            </Box>
          )}
        </Box>
        <Tabs value={activeTab} onChange={handleTabChange}>
          {TAB_KEYS.map((key, idx) => (
            <Tab
              key={key}
              label={TAB_LABELS[key]}
              id={`control-panel-tab-${idx}`}
            />
          ))}
        </Tabs>

        {TAB_KEYS.map((tabKey, idx) => {
          if (tabKey === "keys") {
            return (
              <TabPanel key={tabKey} value={activeTab} index={idx} sx={{ flex: 1, overflow: "auto" }}>
                <ApiKeysTab />
              </TabPanel>
            );
          }
          if (tabKey === "directory") {
            return (
              <TabPanel
                key={tabKey}
                value={activeTab}
                index={idx}
                sx={{ flex: 1, overflow: "auto" }}
              >
                <DirectoryTab />
              </TabPanel>
            );
          }
          const files = getFilesForTab(tabKey);
          const fileNames = Object.keys(files);
          const selected = getSelectedFile(tabKey);

          return (
            <TabPanel
              key={tabKey}
              value={activeTab}
              index={idx}
              sx={{ flex: 1, overflow: "auto" }}
            >
              {fileNames.length === 0 ? (
                <Typography
                  variant="body2"
                  sx={{ color: "text.secondary", mt: 4, textAlign: "center" }}
                >
                  No {TAB_LABELS[tabKey].toLowerCase()} configuration files
                  available.
                </Typography>
              ) : (
                <Box
                  sx={{
                    display: "flex",
                    flexDirection: "column",
                    gap: 2,
                    mt: 2,
                  }}
                >
                  <Select
                    size="small"
                    value={selected}
                    onChange={(e) => handleFileChange(tabKey, e)}
                    sx={{ maxWidth: 400 }}
                    clearable={false}
                  >
                    {fileNames.map((name) => (
                      <MenuItem key={name} value={name}>
                        {name}
                      </MenuItem>
                    ))}
                  </Select>
                  {selected && files[selected] && (
                    <CodeBlock code={files[selected]} language="yaml" />
                  )}
                </Box>
              )}
            </TabPanel>
          );
        })}
      </Box>
    </PageWithTitle>
  );
};

export default ControlPanel;
