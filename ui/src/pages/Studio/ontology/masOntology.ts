//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0

/**
 * The SCOPE MAS execution ontology, encoded for the in-app Ontology Explorer.
 *
 * This is the same vocabulary SCOPE publishes as a WebVOWL visualisation
 * (ioc-project.github.io/scope/semantic/webvowl). It is sourced from this
 * repository's `library-kg` ontology: `docs/ontology.md` and
 * `ontology/extensions/mas-kg-native-extensions.ttl`, which reuse the SCOPE
 * namespace below. The explorer renders classes as nodes, object properties
 * as labelled directed edges, and datatype properties as class attributes.
 */

export const MAS_NAMESPACE =
  "https://ioc-project.github.io/scope-ontology/mas#";

export const WEBVOWL_URL =
  "https://ioc-project.github.io/scope/semantic/webvowl/";

export const ONTOLOGY_DOCS_URL =
  "https://ioc-project.github.io/scope/ontologies.html";

/** Knowledge-graph layers (the `L*` tags in docs/ontology.md section 2). */
export type OntoLayer =
  | "core"
  | "capabilities"
  | "trajectory"
  | "thinking"
  | "infrastructure"
  | "annotation"
  | "provenance"
  | "governance";

export interface OntoLayerInfo {
  id: OntoLayer;
  label: string;
  tag: string;
  description: string;
}

/** Ordered for display (left-to-right in the legend / filter list). */
export const LAYERS: OntoLayerInfo[] = [
  {
    id: "core",
    label: "Core",
    tag: "L0",
    description:
      "Always on. Structural catalog types and the execution instances that ran.",
  },
  {
    id: "capabilities",
    label: "Capabilities",
    tag: "",
    description:
      "Memory, RAG and skill calls and their catalog nodes (opt-in).",
  },
  {
    id: "trajectory",
    label: "Trajectory",
    tag: "",
    description:
      "State and Transition: the content flow through a run (Mealy-style).",
  },
  {
    id: "thinking",
    label: "Thinking",
    tag: "",
    description: "Model thinking/reasoning spans (opt-in).",
  },
  {
    id: "infrastructure",
    label: "Infrastructure",
    tag: "L1",
    description: "The worker/process an execution ran on (opt-in).",
  },
  {
    id: "annotation",
    label: "Annotation",
    tag: "L2",
    description:
      "Point-in-time annotations: routing, context assembly, checkpoints (opt-in).",
  },
  {
    id: "provenance",
    label: "Provenance",
    tag: "L4",
    description: "Per-part context provenance for each LLM prompt (opt-in).",
  },
  {
    id: "governance",
    label: "Governance",
    tag: "L5",
    description:
      "Policy decisions, audit, budget and human-in-the-loop events (opt-in).",
  },
];

export const LAYER_IDS: OntoLayer[] = LAYERS.map((l) => l.id);

export interface OntoClass {
  id: string;
  label: string;
  /** Parent class id (rdfs:subClassOf). Undefined only for the root. */
  parent?: string;
  layer: OntoLayer;
  /** Abstract classes are not instantiated directly. */
  abstract?: boolean;
  comment: string;
  /** Datatype properties declared directly on this class. */
  ownAttributes?: string[];
}

export interface OntoObjectProperty {
  id: string;
  label: string;
  domain: string;
  range: string;
  layer: OntoLayer;
  comment: string;
}

export interface OntoDatatypeProperty {
  id: string;
  label: string;
  type: string;
  comment: string;
}

/**
 * Class hierarchy, following the diagram in docs/ontology.md section 1.
 * `Element` is the root; the four mid-level classes partition the graph.
 */
export const CLASSES: OntoClass[] = [
  {
    id: "Element",
    label: "Element",
    layer: "core",
    abstract: true,
    comment: "Root class of the ontology. Everything in the graph is an Element.",
    ownAttributes: ["id", "name"],
  },

  // -- Structural (types: what the MAS is made of) --------------------------
  {
    id: "StructuralElement",
    label: "StructuralElement",
    parent: "Element",
    layer: "core",
    abstract: true,
    comment:
      "Catalog type describing what the system is made of, not a single run.",
    ownAttributes: ["declared"],
  },
  {
    id: "MAS",
    label: "MAS",
    parent: "StructuralElement",
    layer: "core",
    comment: "The multi-agent system. One per trace.",
    ownAttributes: ["name"],
  },
  {
    id: "Agent",
    label: "Agent",
    parent: "StructuralElement",
    layer: "core",
    comment: "An agent role. One node per agent id, not per invocation.",
    ownAttributes: ["agentId"],
  },
  {
    id: "Worker",
    label: "Worker",
    parent: "StructuralElement",
    layer: "infrastructure",
    comment: "A process an execution ran on (from infrastructure_info).",
    ownAttributes: ["name", "processId", "durableBackend"],
  },
  {
    id: "Capability",
    label: "Capability",
    parent: "StructuralElement",
    layer: "core",
    abstract: true,
    comment: "Abstract parent of LLM, Tool, Processing, Skill and Memory.",
  },
  {
    id: "LLM",
    label: "LLM",
    parent: "Capability",
    layer: "core",
    comment: "A language model used by LLMCalls.",
    ownAttributes: ["name", "provider", "callCount"],
  },
  {
    id: "Tool",
    label: "Tool",
    parent: "Capability",
    layer: "core",
    comment: "A tool invoked by ToolCalls.",
    ownAttributes: ["name", "callCount"],
  },
  {
    id: "Processing",
    label: "Processing",
    parent: "Capability",
    layer: "core",
    comment: "A named internal processing step.",
    ownAttributes: ["name", "callCount"],
  },
  {
    id: "Skill",
    label: "Skill",
    parent: "Capability",
    layer: "capabilities",
    comment: "A skill executed by SkillCalls.",
    ownAttributes: ["name", "callCount"],
  },
  {
    id: "Memory",
    label: "Memory",
    parent: "Capability",
    layer: "capabilities",
    comment: "A store read or written by MemoryCalls and RAGQuery.",
    ownAttributes: ["name", "memoryType"],
  },

  // -- Execution (instances: what actually ran) -----------------------------
  {
    id: "ExecutionElement",
    label: "ExecutionElement",
    parent: "Element",
    layer: "core",
    abstract: true,
    comment:
      "An instance that actually ran; one *Call per trace unit. Not instantiated directly.",
    ownAttributes: [
      "startTime",
      "endTime",
      "duration",
      "spanId",
      "parentSpanId",
      "success",
      "sessionId",
    ],
  },
  {
    id: "Session",
    label: "Session",
    parent: "ExecutionElement",
    layer: "core",
    comment: "One end-to-end run under a single session identity.",
    ownAttributes: ["sessionId", "runId", "appName", "inputQuery", "finalResponse"],
  },
  {
    id: "MASCall",
    label: "MASCall",
    parent: "ExecutionElement",
    layer: "core",
    comment: "The session's top-level call. A task is a MASCall.",
    ownAttributes: ["masName", "masType"],
  },
  {
    id: "AgentCall",
    label: "AgentCall",
    parent: "ExecutionElement",
    layer: "core",
    comment: "One invocation of an agent.",
    ownAttributes: [
      "agentName",
      "agentType",
      "agentSequence",
      "inputContent",
      "outputRaw",
    ],
  },
  {
    id: "ThinkingCall",
    label: "ThinkingCall",
    parent: "ProcessingCall",
    layer: "thinking",
    comment:
      "A model thinking/reasoning span, emitted only from a real thinking start/end pair.",
  },
  {
    id: "CapabilityCall",
    label: "CapabilityCall",
    parent: "ExecutionElement",
    layer: "core",
    abstract: true,
    comment: "Abstract parent of the calls that exercise a Capability.",
  },
  {
    id: "LLMCall",
    label: "LLMCall",
    parent: "CapabilityCall",
    layer: "core",
    comment: "A single call to a language model.",
    ownAttributes: [
      "llmName",
      "modelName",
      "provider",
      "prompt",
      "completion",
      "toolCalls",
      "promptTokenCount",
      "completionTokenCount",
      "totalTokenCount",
      "cacheReadTokenCount",
      "finishReason",
      "responseId",
      "temperature",
    ],
  },
  {
    id: "ToolCall",
    label: "ToolCall",
    parent: "CapabilityCall",
    layer: "core",
    comment: "A single tool invocation.",
    ownAttributes: ["toolName", "toolCallId", "toolArguments", "toolOutput", "barrierId"],
  },
  {
    id: "ProcessingCall",
    label: "ProcessingCall",
    parent: "CapabilityCall",
    layer: "core",
    comment: "A named internal processing step that ran.",
    ownAttributes: ["processingName", "processingType", "inputContent", "processingOutput"],
  },
  {
    id: "SkillCall",
    label: "SkillCall",
    parent: "CapabilityCall",
    layer: "capabilities",
    comment: "A skill execution call; the skill is the Skill it executesSkill.",
  },
  {
    id: "MemoryCall",
    label: "MemoryCall",
    parent: "CapabilityCall",
    layer: "capabilities",
    comment: "A memory store or retrieve call.",
    ownAttributes: ["memoryOperation", "memoryQuery", "resultCount"],
  },
  {
    id: "RAGQuery",
    label: "RAGQuery",
    parent: "MemoryCall",
    layer: "capabilities",
    comment: "A retrieval-augmented generation call; a MemoryCall with a top-k.",
    ownAttributes: ["topK"],
  },

  // -- Trajectory (content flow between steps) ------------------------------
  {
    id: "TrajectoryElement",
    label: "TrajectoryElement",
    parent: "Element",
    layer: "trajectory",
    abstract: true,
    comment: "Content flow through a run. Carries the layer attribute.",
    ownAttributes: ["sessionId", "layer"],
  },
  {
    id: "State",
    label: "State",
    parent: "TrajectoryElement",
    layer: "trajectory",
    comment:
      "A piece of content named by a runtime id. Identical content shares a contentHash.",
    ownAttributes: ["stateNodeId", "contentHash", "content"],
  },
  {
    id: "Transition",
    label: "Transition",
    parent: "TrajectoryElement",
    layer: "trajectory",
    comment:
      "The step one element performs: consumes the States it reads, produces the one it writes.",
    ownAttributes: ["transitionId", "realizesCallId", "transitionTimestamp"],
  },

  // -- Annotations (point-in-time events) -----------------------------------
  {
    id: "CallAnnotation",
    label: "CallAnnotation",
    parent: "Element",
    layer: "annotation",
    comment:
      "A point-in-time annotation attached to a call (routing, context, checkpoints).",
    ownAttributes: ["eventKind", "eventTime", "sessionId", "payload"],
  },
  {
    id: "GovernanceEvent",
    label: "GovernanceEvent",
    parent: "CallAnnotation",
    layer: "governance",
    comment:
      "A policy, audit, budget or human-in-the-loop event. Never changes the call it describes.",
    ownAttributes: ["decision", "policyName", "decisionReason"],
  },
  {
    id: "ContextContribution",
    label: "ContextContribution",
    parent: "CallAnnotation",
    layer: "provenance",
    comment: "One part of the context assembled for an LLM call.",
    ownAttributes: [
      "partId",
      "contextSource",
      "contributionMechanism",
      "tokenEstimate",
      "retained",
    ],
  },
];

/** Object properties (edges), with domain and range. */
export const OBJECT_PROPERTIES: OntoObjectProperty[] = [
  // Containment
  { id: "hasMASCall", label: "hasMASCall", domain: "Session", range: "MASCall", layer: "core", comment: "The session's top-level call." },
  { id: "hasAgentCall", label: "hasAgentCall", domain: "MASCall", range: "AgentCall", layer: "core", comment: "A MAS call spawns agent calls." },
  { id: "belongsToMASCall", label: "belongsToMASCall", domain: "AgentCall", range: "MASCall", layer: "core", comment: "Inverse of hasAgentCall." },
  { id: "hasLLMCall", label: "hasLLMCall", domain: "AgentCall", range: "LLMCall", layer: "core", comment: "Containment of an LLM call." },
  { id: "hasToolCall", label: "hasToolCall", domain: "AgentCall", range: "ToolCall", layer: "core", comment: "Containment of a tool call." },
  { id: "hasProcessingCall", label: "hasProcessingCall", domain: "AgentCall", range: "ProcessingCall", layer: "core", comment: "Containment of a processing call." },
  { id: "hasMemoryCall", label: "hasMemoryCall", domain: "AgentCall", range: "MemoryCall", layer: "capabilities", comment: "Containment of a memory call." },
  { id: "hasSkillCall", label: "hasSkillCall", domain: "AgentCall", range: "SkillCall", layer: "capabilities", comment: "Containment of a skill call." },

  // executes* (typing links)
  { id: "executes", label: "executes", domain: "ExecutionElement", range: "StructuralElement", layer: "core", comment: "Super-property of every executes* edge." },
  { id: "executesSession", label: "executesSession", domain: "Session", range: "MAS", layer: "core", comment: "The MAS a session executes." },
  { id: "executesMAS", label: "executesMAS", domain: "MASCall", range: "MAS", layer: "core", comment: "The MAS a MAS call executes." },
  { id: "executesAgent", label: "executesAgent", domain: "AgentCall", range: "Agent", layer: "core", comment: "The Agent an agent call executes." },
  { id: "executesLLM", label: "executesLLM", domain: "LLMCall", range: "LLM", layer: "core", comment: "The LLM an LLM call executes." },
  { id: "executesTool", label: "executesTool", domain: "ToolCall", range: "Tool", layer: "core", comment: "The Tool a tool call executes." },
  { id: "executesProcessing", label: "executesProcessing", domain: "ProcessingCall", range: "Processing", layer: "core", comment: "The Processing a processing call executes." },
  { id: "executesSkill", label: "executesSkill", domain: "SkillCall", range: "Skill", layer: "capabilities", comment: "The Skill a skill call executes." },
  { id: "executesMemory", label: "executesMemory", domain: "MemoryCall", range: "Memory", layer: "capabilities", comment: "The Memory a memory call executes." },

  // Agent membership and usage
  { id: "belongsToMAS", label: "belongsToMAS", domain: "Agent", range: "MAS", layer: "core", comment: "Agent membership in a MAS." },
  { id: "usesLLM", label: "usesLLM", domain: "Agent", range: "LLM", layer: "core", comment: "An agent uses a language model." },
  { id: "usesTool", label: "usesTool", domain: "Agent", range: "Tool", layer: "core", comment: "An agent uses a tool." },
  { id: "usesCapability", label: "usesCapability", domain: "Agent", range: "Capability", layer: "core", comment: "Declared capability usage." },
  { id: "callsAgent", label: "callsAgent", domain: "ToolCall", range: "Agent", layer: "core", comment: "Delegation from a tool call to an agent." },

  // Infrastructure
  { id: "runsOn", label: "runsOn", domain: "ExecutionElement", range: "Worker", layer: "infrastructure", comment: "The worker an execution ran on." },

  // Trajectory
  { id: "hasInitialState", label: "hasInitialState", domain: "ExecutionElement", range: "State", layer: "trajectory", comment: "The initial State an element reads." },
  { id: "hasFinalState", label: "hasFinalState", domain: "ExecutionElement", range: "State", layer: "trajectory", comment: "The final State an element writes." },
  { id: "hasState", label: "hasState", domain: "ExecutionElement", range: "State", layer: "trajectory", comment: "Every State of a call." },
  { id: "inputTo", label: "inputTo", domain: "State", range: "Transition", layer: "trajectory", comment: "A State consumed by a step." },
  { id: "leadsTo", label: "leadsTo", domain: "Transition", range: "State", layer: "trajectory", comment: "A State produced by a step." },
  { id: "representsExecution", label: "representsExecution", domain: "Transition", range: "ExecutionElement", layer: "trajectory", comment: "Which call a step is." },
  { id: "correspondsToTransition", label: "correspondsToTransition", domain: "ExecutionElement", range: "Transition", layer: "trajectory", comment: "Inverse of representsExecution." },

  // Annotations
  { id: "annotates", label: "annotates", domain: "CallAnnotation", range: "ExecutionElement", layer: "annotation", comment: "An annotation attached to an execution element." },
  { id: "contributesTo", label: "contributesTo", domain: "ContextContribution", range: "LLMCall", layer: "provenance", comment: "A context part contributed to an LLM call." },
];

const classIndex = new Map(CLASSES.map((c) => [c.id, c]));

export function classById(id: string): OntoClass | undefined {
  return classIndex.get(id);
}

/** Direct subclasses of a class. */
export function subclassesOf(id: string): OntoClass[] {
  return CLASSES.filter((c) => c.parent === id);
}

/** Chain of ancestors from the class up to (and including) the root. */
export function ancestorsOf(id: string): OntoClass[] {
  const chain: OntoClass[] = [];
  let current = classById(id)?.parent;
  while (current) {
    const parent = classById(current);
    if (!parent) break;
    chain.push(parent);
    current = parent.parent;
  }
  return chain;
}

/** Depth from the root Element (Element = 0). */
export function depthOf(id: string): number {
  return ancestorsOf(id).length;
}

/** Own attributes plus every inherited one, in hierarchy order (own first). */
export function attributesOf(id: string): string[] {
  const own = classById(id)?.ownAttributes ?? [];
  const inherited = ancestorsOf(id).flatMap((c) => c.ownAttributes ?? []);
  return Array.from(new Set([...own, ...inherited]));
}

/** Distinct datatype properties across every class (for the statistics panel). */
export function datatypeProperties(): OntoDatatypeProperty[] {
  const seen = new Set<string>();
  const out: OntoDatatypeProperty[] = [];
  for (const cls of CLASSES) {
    for (const attr of cls.ownAttributes ?? []) {
      if (seen.has(attr)) continue;
      seen.add(attr);
      out.push({ id: attr, label: attr, type: DATATYPE_KINDS[attr] ?? "string", comment: "" });
    }
  }
  return out.sort((a, b) => a.label.localeCompare(b.label));
}

/** Best-effort XSD-ish type for a datatype property, for display only. */
const DATATYPE_KINDS: Record<string, string> = {
  declared: "boolean",
  retained: "boolean",
  success: "boolean",
  startTime: "number",
  endTime: "number",
  duration: "number",
  temperature: "number",
  topK: "integer",
  resultCount: "integer",
  agentSequence: "integer",
  callCount: "integer",
  promptTokenCount: "integer",
  completionTokenCount: "integer",
  totalTokenCount: "integer",
  cacheReadTokenCount: "integer",
  tokenEstimate: "integer",
  transitionTimestamp: "number",
  eventTime: "number",
  payload: "json",
  toolArguments: "json",
};

export interface OntologyStats {
  classes: number;
  objectProperties: number;
  datatypeProperties: number;
}

export function ontologyStats(): OntologyStats {
  return {
    classes: CLASSES.length,
    objectProperties: OBJECT_PROPERTIES.length,
    datatypeProperties: datatypeProperties().length,
  };
}
