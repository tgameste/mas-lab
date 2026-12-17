<!--
  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
  SPDX-License-Identifier: Apache-2.0
-->
# Healthcare AI Systems: Multi-Agent Systems Measurement with AGNTCY MAS-Lab

## Context

Vijoy Pandey's *Scaling Out Superintelligence* [1] argues that today's agents can connect but cannot think together. Protocols such as MCP and A2A, and the AGNTCY stack (OASF, Agent Directory, Identity, SLIM, Observability), solve the *syntactic* layer. The Internet of Cognition adds the next layers. Cognition State Protocols give agents shared intent. A Cognition Fabric gives them shared context. Cognition Engines give them collective innovation: accelerators, plus guardrails for security, cost and compliance.

**Complex healthcare AI systems.** Cisco customers need an AI systems architecture that only Cisco can provide. These architectures and patterns have distinct points of integration where AI can be brought to bear in a trustworthy, secure and flexible manner. The systems will often include **agentic assemblies**: agentic applications that host multiple agents, model access and compliance policies. The healthcare agents will be built by multiple organizations.

![Cisco Health AI layered architecture](images/cisco-health-ai-stack.png)

<p class="figcap">Figure 1. Cisco Health AI: applications and data, orchestration and control, network fabric, compute and storage layers.</p>

Healthcare systems integrators and Cisco clients must take responsibility for ensuring that deployed assemblies are trustworthy for their customers' use cases. Below we describe how to use Outshift MAS-Lab, the AGNTCY Directory and the AGNTCY Observability framework to increase confidence in the quality and dependability of healthcare AI systems.

**Belmont Maternal Health Intelligence Platform.** The Belmont Maternal Health System is an AI-enabled healthcare and research initiative. It is led by Belmont University in Nashville, Tennessee, with Cisco, healthcare providers, community organizations and technology partners.

- **Objective.** Improve maternal and fetal health outcomes by addressing four problems:
  - fragmented healthcare information;
  - inadequate prenatal care;
  - delayed identification of high-risk pregnancies;
  - poor coordination among providers.
- **Population.** Women of reproductive age, from preconception through pregnancy and postpartum care, with particular emphasis on underserved populations.
- **Two interconnected capabilities:**
  - a **Maternal Health Intelligence Platform** for clinical risk assessment, personalized care pathways, patient engagement and coordinated interventions;
  - a **Research and Education Portal**, where researchers analyze population health information, evaluate AI models and investigate maternal health outcomes.

The proposed architecture combines Cisco AI infrastructure, Splunk observability, Webex communications, AGNTCY-based AI agents, and standards-based interoperability using FHIR.

Figure 2 shows the platform connecting maternal health providers across Tennessee. It is organized in layers:

- **FHIR as the single source of truth.** A FHIR API gateway (HL7 FHIR R4/R5, SMART on FHIR, OAuth 2 and OpenID Connect, audit) fronts the core FHIR services and one FHIR data layer holding clinical and administrative resources.
- **AI and analytics services.** These read from that layer: risk prediction and stratification, care-gap identification, care-pathway recommendations, conversational AI, and population and outcome analytics.
- **Care plan execution.** A CareFlow execution agent orchestrates FHIR CarePlans and Tasks.
  - It reaches patients through Webex Connect (SMS, WhatsApp, RCS, email, voice, web and mobile).
  - It hands off to clinicians and care managers through Webex Contact Center when a person must intervene.
- **Downstream exchange.** Information flows to public health, payers, pharmacies and quality reporting (eCQMs), and through the Tennessee Health Information Exchange (TNHIE).
- **Clinical programs and standards.** The care plans follow AIM maternal safety bundles and WHO antenatal care guidance, on USCDI v3, CARIN BB, IHE and HIPAA controls.

The program's success measures are:

- improving prenatal resource access by 7%;
- providing educational resources to 80% of eligible patients;
- delivering more than 90% of notifications within 48 hours.

The Belmont dashboard also tracks maternal mortality reduction, neonatal co-morbidity reduction, and patient trust and satisfaction against targets. The notification measure is the one the primary use case below serves directly.

![Belmont FHIR-centric maternal health AI architecture](images/belmont-fhir-maternal-health-architecture.jpg)

<p class="figcap">Figure 2. Belmont Maternal Health Intelligence Platform: FHIR-centric maternal health AI architecture, with example provider sites, consumer channels, AI services, care plan execution and health information exchange.</p>

**Primary use case: Risk Notifications.** Each participating mother-to-be has a Maternal Health Risk Classification: a persistent, multi-domain risk state that every new clinical event re-evaluates. The MVP exercises the blood-pressure and hypertension domain. The state is:

- **assembled** from clinical evidence: FHIR observations plus the participant's context and history;
- **evaluated** by specialized sub-agents, each applying a validated, domain-specific risk model to that evidence;
- **reconciled** by the Risk Agent Supervisor into one coherent risk state and recommendation;
- **governed** by clinical policy, not by the model alone, which sets the materiality thresholds, the classification protocol and the escalation rules;
- **acted on** only through a human decision gate. No classification change applies until the responsible clinician approves it.

The changes in this repository take this use case one step toward the Internet of Cognition. They run a multi-agent maternal-risk system on Cisco's internal OpenShift platform and register its agents in an AGNTCY Directory [4, 5]. They measure its clinical decisions against public benchmarks [2, 3], and its coordination behaviour with the AGNTCY Metrics Computation Engine (MCE) [6]. The paper's thesis is that collective intelligence must be observable and governed before it can be trusted. In medicine that requirement is not optional.

![Clinical workflows and AI agents, from signal to action](images/clinical-workflows-ai-agents.jpg)

<p class="figcap">Figure 3. Risk Notifications: clinical workflow and AI agent architecture, from signal to action.</p>

## 1. Testing challenges

Testing a clinical multi-agent system is harder than testing a model. Four challenges shaped the work.

- **Multiple testing frameworks.** Each benchmark defines success differently:
  - HealthBench [3] grades a model's last turn against physician rubrics, using a model-based grader;
  - MedAgentBench [2] counts a task as done only when the FHIR transaction verifies against its reference solution;
  - our labelled cases score agreement with a declared clinical ruleset;
  - MCE [6] scores the coordination trajectory, not the answer.

  No single score can stand in for the others, so each needs its own grader and its own result.
- **Synthetic data generation for maternal health scenarios.** Real patient conversations cannot be used in a lab. Public benchmarks also rarely carry the structured values the risk rules need: blood pressure, gestational age and biomarkers.
  - We therefore write synthetic, labelled maternal scenarios (for example, `synth-severe-31w4d`: 31 weeks 4 days, 162/108 mmHg).
  - Each scenario states the decision its ruleset requires.
  - A separate holdout set guards against tuning the rules to the cases.
- **Measuring agentic assemblies across model configurations.** The unit under test is the assembly: supervisor, domain agents, guardrails and the models behind them.
  - Swapping a model must not mean rewriting the system. MAS-Lab overlays and `--override` change one agent's model without copying the manifest.
  - This lets the same assembly be measured, for example, with MedGemma 2 E4B or 26B MoE behind the agents.
  - Published model scores are a reference point only, until the configuration has been reproduced in this environment.
- **Adapters from medical benchmarks to MAS-Lab.** Every benchmark ships its own format and grader. Each needs an adapter that turns it into a MAS-Lab dataset and experiment, and keeps the benchmark's own scoring, so that results stay comparable with the published ones. Section 4 describes the adapters built so far.

![From medical benchmarks to reproducible multi-agent evaluation](images/benchmarks-to-multi-agent-evaluation.jpg)

<p class="figcap">Figure 4. From medical benchmarks to reproducible multi-agent evaluation: benchmark sources, the library-healthcare-eval adapters, the maternal-risk multi-agent system under test, and the 11 December 2026 results.</p>

## 2. Deployment on Cisco RunOn (OpenShift containers)

MAS-Lab runs in the OpenShift project `iofa-infra-rtp` on the CAE cluster `np-rtp-01`. It is served at `iofa-ai-iofa-infra-rtp.cloudapps.cisco.com`, with edge TLS termination.

- **Requirement: every container we deploy comes from `containers.cisco.com`.** The cluster's image-signature policy rejects public registries such as `ghcr.io` (`SignatureValidationFailed`). Every MAS-Lab, Directory and telemetry container must therefore be built for `linux/amd64`, pushed to `containers.cisco.com/tgameste/healthcare-ai`, and deployed from there. This applies to third-party images as well:
  - MAS-Lab's own images are built from `deploy/openshift/Dockerfile.backend` and `Dockerfile.ui`.
  - The Directory's apiserver and reconciler are built from the `agntcy/dir` source.
  - Third-party images (PostgreSQL, Zot and the OpenTelemetry collector) are mirrored into the same repository.
  - Every manifest and Helm value names a `containers.cisco.com` image. For the Directory, a `helm template` check confirms this before each install.
  - On 17 December 2026, all seven of these containers on the cluster ran from `containers.cisco.com`.
- **Workloads.**
  - `mas-lab-backend` is the FastAPI controller (`iofa-backend.yaml`).
  - `mas-lab-ui` serves the nginx UI with a runtime `env-config.js` (`iofa-ui.yaml`).
  - Both run as non-root, with a `RuntimeDefault` seccomp profile and read-only root filesystems.
  - One host serves both: `/api` routes to the backend and `/` to the UI.
  - `buildconfig.yaml` provides an in-cluster Docker build as an alternative path.
- **Telemetry.** `otel-collector.yaml` receives OTLP on ports 4317 and 4318, and the backend exports to it [7].
- **Platform constraints that shaped the design:**
  - `standard-csi` cannot provision volumes in this availability zone, so persistent claims use `cbs`.
  - The project's 2 Gi `cbs` quota is spent on the Directory, so the backend and collector use `emptyDir` volumes.
  - Results and keys set at runtime therefore do not survive a restart. The backend re-seeds the healthcare results into `/data/labs` on every start. Keys are re-entered through Settings and never baked into an image.

## 3. Orchestration with Ansible

The mas-lab repository contains no Ansible playbook, role or inventory. The application deploy shown above is done with image builds, `oc apply` and `helm`.

Ansible lives in the companion repository `Cisco-AI-PODs`, a collection (`cisco.aipod`) that builds a Cisco AI POD from bare metal up:

- Intersight and UCS server profiles;
- Nexus Dashboard and the backend, frontend and management fabrics;
- Everpure storage with Portworx;
- OpenShift itself;
- Splunk observability.

OpenShift is covered by two playbooks:

- `deploy_openshift_phase1` installs the cluster.
- `deploy_openshift_phase2` configures it after install, through the roles `openshift_auth`, `openshift_certificates`, `openshift_gitea`, `openshift_argo_cd` and `openshift_gitops`.
- The GitOps role delivers each platform service as an Argo CD application, with sync waves ordering operators before their instances. These services include the NVIDIA GPU and NIM operators, OpenShift AI, and the OpenTelemetry and Tempo operators.

For this tenant the collection holds:

- an `iofa` inventory for Nexus Dashboard and one backend fabric;
- Intersight scoped to the `iofa-infra-rtp` resource group;
- a CPU tool agent manifest for the same project (`deploy/cae/iofa-agent`, running as `iofa-ai`).

The CAE cluster used here is managed by Cisco IT, so those playbooks did not build it. MAS-Lab and the Directory were applied to the tenant directly.

The layering is nonetheless the same: Ansible builds and governs the platform, and GitOps delivers the applications. On an AI POD, MAS-Lab, the Directory and the collector become three more Argo CD applications in `openshift_gitops`. Their manifests and Helm overlay in this repository are the inputs. That role is the next step.

![MAS-Lab healthcare AI on OpenShift](images/mas-lab-healthcare-ai-on-openshift.jpg)

<p class="figcap">Figure 5. MAS-Lab healthcare AI on OpenShift: container builds and image supply, the CAE tenant's workloads and constraints, and the Ansible and Argo CD orchestration on the Cisco AI POD, the planned deployment target.</p>

## 4. Healthcare agent testing that drives experiments

A new library, `library-healthcare-eval`, adapts medical benchmarks into MAS-Lab datasets and experiments. It runs them against the shipped **maternal-risk supervisor**. The supervisor coordinates three domain agents: cardiovascular, hypertension and pre-eclampsia. Each agent call passes through a **contract enforcement point**, which is the paper's guardrail cognition engine [1] in concrete form.

- **Labelled cases.** `maternal-risk-cases` holds 30 conversations plus a 7-case holdout.
  - Each case is labelled with the decision that ruleset 0.2 requires.
  - Result: 30 of 30 and 7 of 7 agree.
  - A SHA-256 hash of all decisions proves that a second run reproduces them exactly.
- **HealthBench maternal subset.** HealthBench [3] has 5,000 multi-turn health conversations, graded on 48,562 rubric criteria written by 262 physicians. Its 455 maternal conversations were run on 11 December 2026:
  - the parser accepted a blood pressure in 7 conversations and a gestational age in 46;
  - the provider decision gate opened once.

  These low numbers are the finding: real conversations rarely contain the structured values the rules need.
- **MedAgentBench.** MedAgentBench [2] is 300 physician-written tasks run against a FHIR environment with 100 patient profiles. Its best reported model succeeds on 69.67% of tasks.
  - Our adapter converts these tasks and keeps the benchmark's own `refsol` grader.
  - The experiment refuses to run until the FHIR server is bound. Scoring the chat instead of the FHIR transaction would report false success.
- **Agent changes driven by the tests:**
  - a date is no longer read as a blood pressure;
  - a single hypertensive reading stays provisional until a repeat reading agrees;
  - pre-eclampsia is proposed only when elevated pressure is joined by PlGF under 100 or a uterine-artery PI of at least 1.6.

## 5. Why these measurements matter for accuracy and benchmarking

In healthcare, an aggregate score can hide the failures that matter. The measurements are built around four rules.

- **Determinism is a safety property.** The decision hash makes any change in clinical behaviour between versions visible and reviewable.
- **Coverage before accuracy.** The HealthBench parse rates show that a system which scores 100% on clean cases can rarely act on real dialogue. Accuracy on curated cases alone would overstate readiness.
- **Measure the right thing.** A HealthBench score requires a model completion graded against every physician rubric item [3]. The maternal prompts ship without completions, so the rubric score is reported as absent rather than estimated. Likewise, MedAgentBench success is a verified FHIR transaction [2], so no score is reported until one is executed.
- **Gates stay separate from aggregates.** Patient safety and authorization remain pass/fail. Every result records `clinical_certification: false`. Published figures, such as the MedGemma 2 results cited in the library README, are labelled as not reproduced.

This is the evidence base the Internet of Cognition needs [1]. Before agents negotiate and share context in clinical workflows, each agent's decisions must be reproducible, its coverage known, and its guardrails measurable.

## 6. AGNTCY Directory on the OpenShift project

The AGNTCY Directory [4] runs in the same project as MAS-Lab. It was installed as Helm release `dir-release` (chart `dir-0.1.0`) from the `agntcy/dir` chart, with the overlay `deploy/openshift/directory/values-iofa-infra-rtp.yaml`.

- **Components.**
  - The apiserver and reconciler are built from the dir checkout (`cd723eb0`).
  - PostgreSQL and the Zot OCI store are mirrored.
  - All four images are pulled from `containers.cisco.com` only, as Section 2 requires.
- **Storage and credentials.**
  - Each store has a 1 Gi `cbs` volume.
  - PostgreSQL uses SCRAM-SHA-256 authentication.
  - Its generated password lives only in the OpenShift Secret `dir-pg-password`.
- **Access.** SPIRE and authentication are off, and there is no Route. The Directory is reachable only inside the project, or through `oc port-forward`.
- **Records.** The four maternal-risk agents are published as OASF 1.1.0 records [5]. This is the paper's *discovery* step: agents are findable by their declared skills.
- **Integration.**
  - The controller's `/api/directory` routes call the Directory's gRPC `SearchRecords` endpoint at `dir-release-apiserver:8888`.
  - A new **Directory** tab in the Control Panel lists records with their skills and locators, and lets an operator enable or disable each one.
  - `mas-ctl directory publish` accepts OASF records and refuses MAS-Lab manifests.

## 7. Use of MCE

`library-healthcare-eval/observability.py` exports each maternal-risk run as OpenTelemetry spans that mirror the real agent topology:

- one supervisor span;
- one contract-enforcement tool span per domain, marked Error when the call is rejected;
- a domain-agent span only when the call is admitted.

MAS-Lab's MCE v1 provider (`library-lab/eval/mcev1.py`) then computes the AGNTCY trajectory metrics [6]. On the HealthBench run (455 sessions, 2,754 spans):

| Metric | Result | Meaning |
| --- | --- | --- |
| Agent-to-agent transitions | Supervisor to cardiovascular 431, to pre-eclampsia 24 | The routing actually taken |
| Cycles | 0 | No agent loops |
| Graph determinism (edit distance) | 0.30 | Variation of the coordination graph between sessions |
| Tool error rate | 31.6% (7.8% on labelled cases) | Share of agent calls the contract enforcement point rejected |

The tool error rate is a guardrail-activation rate, not a malfunction count: it quantifies how often governance intervened. LLM-as-judge metrics are reported as *not computed*, each with its reason: this agent makes no LLM calls. No placeholder scores are ever written.

## 8. MCE views in the studio

- The experiment page has a new **MCE metrics** section and opens `mce.html` automatically. The report is styled to match the studio and shows the transition bars and summary statistics.
- The scorecard, the per-category CSV and the raw OTel spans sit alongside it as output files.
- The backend seeds three experiments on start, so the views are available on the cluster without re-running anything:
  - `maternal-risk-healthbench`;
  - `maternal-risk-cases-0.2`;
  - `maternal-risk-cases-holdout-0.2`.

## 9. UI enhancements: integrated AI Assistant with workflow execution

The studio has a new AI Assistant panel, docked beside every page and scoped to the open library (Healthcare Eval in Figure 6). It has two tabs. **Assistant** is the conversation. **Actions** lists workflow runs that are waiting for the user.

- **Declared workflows.**
  - Each library declares its workflows in YAML: a title, a description, a slash command, and ordered steps.
  - The assistant library ships five: `/overview` (project overview), `/tour` (library tour), `/review` (app review), `/run` (run an app) and `/experiment` (run an experiment).
  - A user starts one with its command, by asking in plain language, or with **Suggest this workflow**.
- **Approval before action.**
  - Steps that only read or summarise run on their own.
  - A step that runs something, an app or an experiment, waits for **Approve** or **Reject**.
  - In Figure 6, *Run an experiment* on `healthcare-eval` is held at step 1, `run-experiment`, before it summarises the outcome and opens the experiments page.
- **Runs live in the assistant; the canvas holds objects.**
  - Workflow runs, their steps and their results stay in the assistant thread.
  - Users add result objects to a per-conversation canvas only explicitly.
  - The assistant can start a workflow from the tiles placed there.
- **Why it matters here.** Experiments on clinical agents are run, summarised and reviewed in one place. Every run that executes code passes a human approval gate first, the same human-in-the-loop principle the risk supervisor applies to clinical decisions.

![MAS-Lab AI Assistant running an experiment workflow](images/ai-assistant-workflow-execution.png)

<p class="figcap">Figure 6. The AI Assistant beside the Experiments page: a run-experiment workflow on the healthcare-eval library waits for approval before it runs.</p>

## Status and next steps

The cluster state was verified live on 17 December 2026:

- the Directory's four pods are running and its two 1 Gi `cbs` volumes are bound;
- `mas-lab-backend`, `mas-lab-ui` and `otel-collector` are running;
- the backend's Directory route returns the four maternal-risk records, plus the Directory's own record;
- all three healthcare experiments are present.

Next steps:

1. MAS-Lab, the Directory and the collector as Argo CD applications in the `cisco.aipod` `openshift_gitops` role.
2. Persistent storage for results and keys.
3. HealthBench completions graded by the official grader.
4. MedAgentBench bound to its FHIR environment.
5. LLM-backed agents, so that MCE's judge metrics can measure the shared intent and context the Internet of Cognition calls for.

## References

1. V. Pandey. *Scaling Out Superintelligence: Building an Internet of Cognition for Distributed Artificial Superintelligence.* Outshift by Cisco, white paper V.2, January 2026.
2. Y. Jiang, K. C. Black, G. Geng, D. Park, J. Zou, A. Y. Ng, J. H. Chen. *MedAgentBench: A Realistic Virtual EHR Environment to Benchmark Medical LLM Agents.* arXiv:2501.14654, 2025. <https://arxiv.org/abs/2501.14654>
3. R. K. Arora, J. Wei, R. Soskin Hicks, P. Bowman, J. Quiñonero-Candela, F. Tsimpourlas, M. Sharman, M. Shah, A. Vallone, A. Beutel, J. Heidecke, K. Singhal. *HealthBench: Evaluating Large Language Models Towards Improved Human Health.* OpenAI, May 2025; arXiv:2505.08775. <https://cdn.openai.com/pdf/bd7a39d5-9e9f-47b3-903c-8b847ca650c7/healthbench_paper.pdf>
4. AGNTCY. *Agent Directory Service.* <https://github.com/agntcy/dir>
5. AGNTCY. *Open Agentic Schema Framework (OASF).* <https://github.com/agntcy/oasf>
6. AGNTCY. *Metrics Computation Engine,* telemetry-hub. <https://github.com/agntcy/telemetry-hub/tree/main/metrics_computation_engine>
7. AGNTCY. *Observe: OpenTelemetry instrumentation for multi-agent systems.* <https://github.com/agntcy/observe>
