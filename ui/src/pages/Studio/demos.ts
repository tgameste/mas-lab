//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0

/** A Cognition Protocols demo, surfaced in the Build stage of the Studio. */
export interface StudioDemo {
  id: string;
  title: string;
  tagline: string;
  /** Which protocol the demo exercises. */
  protocols: ("ACCORD" | "CONCORD")[];
  /** The published demo page (with screen recordings). */
  docUrl: string;
}

const DEMOS_BASE = "https://ioc-project.github.io/cognition-protocols/demos/";

export const DEMOS: StudioDemo[] = [
  {
    id: "coding-architect-team",
    title: "Coding Architect Team",
    tagline:
      "Architect agents, each right from a different position, reach one committed design decision.",
    protocols: ["CONCORD"],
    docUrl: `${DEMOS_BASE}coding-architect-team/`,
  },
  {
    id: "sre-triage",
    title: "SRE Triage",
    tagline:
      "A lead and specialists investigate an incident and converge on a single fix.",
    protocols: ["ACCORD", "CONCORD"],
    docUrl: `${DEMOS_BASE}sre-triage/`,
  },
  {
    id: "e-commerce",
    title: "E-commerce",
    tagline:
      "Agents coordinate across an order flow, aligning intent before acting.",
    protocols: ["ACCORD", "CONCORD"],
    docUrl: `${DEMOS_BASE}e-commerce/`,
  },
  {
    id: "customer-renewal-discount",
    title: "Customer Renewal Discount",
    tagline:
      "A renewal team settles on a discount under conflicting objectives.",
    protocols: ["CONCORD"],
    docUrl: `${DEMOS_BASE}customer-renewal-discount/`,
  },
  {
    id: "hiddenbench",
    title: "HiddenBench",
    tagline:
      "A benchmark surfacing the silent cognitive failures monitoring cannot see.",
    protocols: ["ACCORD", "CONCORD"],
    docUrl: `${DEMOS_BASE}hiddenbench/`,
  },
  {
    id: "guided-tour",
    title: "Guided Tour",
    tagline: "A walkthrough of the protocols end to end.",
    protocols: ["ACCORD", "CONCORD"],
    docUrl: `${DEMOS_BASE}guided-tour/`,
  },
];
