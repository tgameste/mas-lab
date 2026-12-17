//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { describe, it, expect } from "vitest";
import {
  CLASSES,
  OBJECT_PROPERTIES,
  LAYER_IDS,
  ancestorsOf,
  attributesOf,
  classById,
  datatypeProperties,
  depthOf,
  ontologyStats,
  subclassesOf,
} from "./masOntology";

describe("masOntology data integrity", () => {
  it("has exactly one root class (Element)", () => {
    const roots = CLASSES.filter((c) => !c.parent);
    expect(roots.map((c) => c.id)).toEqual(["Element"]);
  });

  it("every non-root class has a parent that exists", () => {
    for (const cls of CLASSES) {
      if (!cls.parent) continue;
      expect(classById(cls.parent), `${cls.id} -> ${cls.parent}`).toBeDefined();
    }
  });

  it("class ids are unique", () => {
    const ids = CLASSES.map((c) => c.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it("the hierarchy is acyclic (every class reaches Element)", () => {
    for (const cls of CLASSES) {
      const ancestors = ancestorsOf(cls.id);
      if (cls.id === "Element") {
        expect(ancestors).toHaveLength(0);
      } else {
        expect(ancestors.at(-1)?.id).toBe("Element");
      }
    }
  });

  it("every class uses a known layer", () => {
    for (const cls of CLASSES) {
      expect(LAYER_IDS).toContain(cls.layer);
    }
  });

  it("every object property has a domain and range that are known classes", () => {
    for (const prop of OBJECT_PROPERTIES) {
      expect(classById(prop.domain), `${prop.id} domain`).toBeDefined();
      expect(classById(prop.range), `${prop.id} range`).toBeDefined();
    }
  });

  it("object property ids are unique", () => {
    const ids = OBJECT_PROPERTIES.map((p) => p.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it("depthOf measures distance from the root", () => {
    expect(depthOf("Element")).toBe(0);
    expect(depthOf("StructuralElement")).toBe(1);
    expect(depthOf("LLM")).toBe(3); // Element > StructuralElement > Capability > LLM
    expect(depthOf("RAGQuery")).toBe(4); // ... > CapabilityCall > MemoryCall > RAGQuery
  });

  it("subclassesOf returns direct children only", () => {
    const children = subclassesOf("Element").map((c) => c.id).sort();
    expect(children).toEqual(
      ["CallAnnotation", "ExecutionElement", "StructuralElement", "TrajectoryElement"].sort(),
    );
  });

  it("attributesOf includes inherited attributes", () => {
    const attrs = attributesOf("LLMCall");
    // own
    expect(attrs).toContain("modelName");
    // inherited from ExecutionElement
    expect(attrs).toContain("duration");
    // inherited from the Element root
    expect(attrs).toContain("id");
    // de-duplicated
    expect(new Set(attrs).size).toBe(attrs.length);
  });

  it("datatypeProperties are distinct and non-empty", () => {
    const props = datatypeProperties();
    expect(props.length).toBeGreaterThan(0);
    expect(new Set(props.map((p) => p.id)).size).toBe(props.length);
  });

  it("ontologyStats are self-consistent", () => {
    const stats = ontologyStats();
    expect(stats.classes).toBe(CLASSES.length);
    expect(stats.objectProperties).toBe(OBJECT_PROPERTIES.length);
    expect(stats.datatypeProperties).toBe(datatypeProperties().length);
  });
});
