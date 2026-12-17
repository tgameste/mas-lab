//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import type { ReactNode } from "react";
import { Box, Link, Stack, Typography } from "@open-ui-kit/core";

import particleSphere from "@/assets/studio/particle-sphere.png";

export const STUDIO_TEXT = {
  strong: "#d3d8df",
  medium: "#bbc1c9",
  weak: "#a6adb6",
  brand: "rgba(255, 255, 255, 0.8)",
  link: "#649ef5",
} as const;

export const STUDIO_ACCENT = {
  magenta: "#f57398",
  violet: "#8a95ff",
  cyan: "#0bb2b8",
  cyanBorder: "#4ad9d9",
  tabActive: "#1f92b7",
} as const;

export const HEADING_FONT = '"Sharp Sans", "Inter", system-ui, sans-serif';

export const GLASS = {
  background: "rgba(19, 26, 35, 0.5)",
  border: "1px solid #414a56",
  backdropFilter: "blur(12px)",
} as const;

export const BRAND_GRADIENT = `linear-gradient(90deg, ${STUDIO_ACCENT.magenta} 25%, ${STUDIO_ACCENT.violet} 50%, ${STUDIO_ACCENT.cyan} 75%)`;

/** Blurred ellipses and the particle sphere behind the Studio Build screens. */
export function StudioBackdrop({ sphere = true }: { sphere?: boolean }) {
  const ellipse = (sx: Record<string, unknown>) => (
    <Box sx={{ position: "absolute", borderRadius: "50%", filter: "blur(120px)", ...sx }} />
  );
  return (
    <Box aria-hidden sx={{ position: "absolute", inset: 0, overflow: "hidden", pointerEvents: "none", zIndex: 0 }}>
      {ellipse({ left: "-33%", top: -400, width: "100%", height: 800, background: "rgba(11, 178, 184, 0.10)" })}
      {ellipse({ left: "-33%", top: -300, width: "100%", height: 600, background: "rgba(49, 95, 216, 0.16)" })}
      {ellipse({ left: 0, top: -100, width: "50%", height: 200, background: "rgba(245, 115, 152, 0.10)" })}
      {sphere && (
        <>
          <Box
            sx={{
              position: "absolute",
              left: 0,
              top: 150,
              width: "100%",
              aspectRatio: "1908 / 563",
              overflow: "hidden",
              mixBlendMode: "lighten",
              opacity: 0.4,
            }}
          >
            <Box
              component="img"
              src={particleSphere}
              alt=""
              sx={{ position: "absolute", left: 0, top: "-28.72%", width: "100%", height: "136.56%" }}
            />
          </Box>
          <Box
            sx={{
              position: "absolute",
              right: 0,
              top: 100,
              width: { xs: "90%", md: "55%" },
              aspectRatio: "1046 / 655",
              overflow: "hidden",
              mixBlendMode: "lighten",
              opacity: { xs: 0.45, md: 1 },
            }}
          >
            <Box
              component="img"
              src={particleSphere}
              alt=""
              sx={{ position: "absolute", left: "-82.39%", top: "-17.36%", width: "182.39%", height: "117.36%" }}
            />
          </Box>
        </>
      )}
    </Box>
  );
}

export function GradientText({ children }: { children: ReactNode }) {
  return (
    <Box
      component="span"
      sx={{
        backgroundImage: BRAND_GRADIENT,
        backgroundClip: "text",
        WebkitBackgroundClip: "text",
        color: "transparent",
      }}
    >
      {children}
    </Box>
  );
}

export function HeroHeading({ lead, accent }: { lead: string; accent: string }) {
  return (
    <Typography
      component="h1"
      sx={{
        fontFamily: HEADING_FONT,
        fontWeight: 700,
        fontSize: { xs: 36, md: 48 },
        lineHeight: 1.3,
        color: STUDIO_TEXT.strong,
        m: 0,
      }}
    >
      {lead} <GradientText>{accent}</GradientText>
    </Typography>
  );
}

export function StudioFooter() {
  const year = new Date().getFullYear();
  return (
    <Stack
      direction="row"
      sx={{ justifyContent: "space-between", alignItems: "center", py: "24px", position: "relative", zIndex: 1 }}
    >
      <Typography variant="caption" sx={{ color: STUDIO_TEXT.medium }}>
        © {year} Cisco Systems, Inc.
      </Typography>
      <Stack direction="row" sx={{ gap: "24px" }}>
        {[
          { label: "Privacy policy", href: "https://www.cisco.com/c/en/us/about/legal/privacy-full.html" },
          { label: "Terms of service", href: "https://www.cisco.com/c/en/us/about/legal/terms-conditions.html" },
        ].map((link) => (
          <Link
            key={link.label}
            href={link.href}
            target="_blank"
            rel="noopener noreferrer"
            sx={{ color: STUDIO_TEXT.link, fontSize: 12, fontWeight: 600 }}
          >
            {link.label}
          </Link>
        ))}
      </Stack>
    </Stack>
  );
}
