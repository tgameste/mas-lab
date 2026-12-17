# AGNTCY Directory on os-cae Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `mas-ctl directory publish` and `mas-ctl directory search`, and deploy the AGNTCY Directory Helm release into the OpenShift project `os-cae`.

**Architecture:** The commands shell out to `dirctl` with `--auth-mode none` and a server address. The Directory chart from the local agntcy/dir checkout is installed in `os-cae` with SPIRE and auth off, no Route, and a NetworkPolicy that allows `iofa-infra-rtp` to reach port 8888. The mas-lab Deployment is not changed.

**Tech Stack:** Click, PyYAML, dirctl, Helm, OpenShift (`oc`).

## Global Constraints

- Client is `dirctl`. No Python gRPC client and no Kubernetes Job.
- Authentication and SPIRE are off. There is no Route.
- The operator uses `oc port-forward` to `localhost:8888`.
- A NetworkPolicy allows pods in `iofa-infra-rtp` to open TCP 8888 to the apiserver.
- `directory publish` accepts an OASF record file. A mas-lab manifest (`kind` `mas`, `app`, `workflow`, or `agent`) is refused. `dirctl` is not started for that file.
- The PostgreSQL password is supplied at install time from the environment. It is not written into the repo.
- The Helm chart stays in `/Users/theodoregamester/code_dev/agntcy/dir`. mas-lab stores the values overlay, the NetworkPolicy, and the install notes.
- Image repositories and tags stay on the chart defaults. If a `ghcr.io` pull fails, stop.
- Every PersistentVolumeClaim uses `storageClassName: standard-csi`.
- Agents do not call the Directory. The mas-lab backend Deployment is unchanged.

---

### Task 1: directory CLI

**Files:**
- Create: `ctl/src/mas/ctl/cli/commands/directory.py`
- Modify: `ctl/src/mas/ctl/cli/main.py`
- Test: `ctl/tests/test_directory_cli.py`

**Interfaces:**
- Consumes: `dirctl` on `PATH`; env `DIRECTORY_CLIENT_SERVER_ADDRESS`
- Produces: Click group `directory` with `publish PATH` and `search [ARGS...]`

- [ ] Write failing tests in `ctl/tests/test_directory_cli.py`
- [ ] Run `pytest ctl/tests/test_directory_cli.py -q` and confirm collection or import failure
- [ ] Implement the command and register it in `LAZY_COMMANDS`
- [ ] Run `pytest ctl/tests/test_directory_cli.py ctl/tests/test_cli_lazy_commands.py -q` and confirm pass

### Task 2: OpenShift manifests

**Files:**
- Create: `deploy/openshift/directory/values-os-cae.yaml`
- Create: `deploy/openshift/directory/networkpolicy.yaml`
- Create: `deploy/openshift/directory/README.md`

- [ ] Write the values overlay, NetworkPolicy, and README from the spec
- [ ] `helm dependency build` the chart, then `helm template` and confirm no Route, no ClusterSPIFFEID, auth disabled, and every PVC uses `standard-csi`

### Task 3: Deploy and check

- [ ] `helm install dir-release` into `os-cae` with `DIR_PG_PASSWORD` from the environment
- [ ] `oc apply` the NetworkPolicy
- [ ] Wait until apiserver, reconciler, Zot, and PostgreSQL are Running
- [ ] Port-forward and publish one OASF record, then search for it

---
