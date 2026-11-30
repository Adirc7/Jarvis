---
name: jarvis-interface-design
description: Design or refine the Jarvis desktop assistant interface, including its responsive HUD, shared 3D core, interactive memory knowledge graph, system pipeline, controls, and future-module previews. Use for Jarvis UI mockups, prototypes, and frontend implementation; do not use for voice-model training or backend-only work.
---

# Jarvis Interface Design

Build a desktop-first assistant UI that feels cinematic while remaining readable, truthful, and practical on the user's laptop.

## Product Ground Truth

- Jarvis is the primary character and English voice.
- Friday is the Sinhala-speaking persona; her voice is still being developed from a Sinhala/Emma blend.
- Keep the shared system core visually stable when switching personas. Its white-hot gold nucleus, dense amber/gold wire cage, broken circular rails, radial beams, and independently rotating particle shell form a fixed gold identity. Persona changes may affect labels, voice indicators, and a restrained secondary accent, but not the core itself.
- Distinguish current capabilities from prerequisites and future work with `LIVE`, `FOUNDATION`, and milestone labels such as `M3` or `M7`. Never present a simulated sensor or unfinished feature as connected.
- Keep risky computer actions behind a confirmation view and retain a visible manual override or kill switch.

## Workflow

1. Inspect the existing layout and state model before changing presentation. For capability labels, start with `docs/CODEX_IMPROVEMENT_SUGGESTIONS.md`, then revalidate against `DECISIONS.md`, `ROADMAP.md`, `IMPLEMENTATION_PLAN.md`, the latest `DEVLOG.md`, code, and tests. Existing mockup labels are never implementation evidence.
2. Read [references/visual-language.md](references/visual-language.md) for the visual system and component recipes.
3. Preserve working interactions and state persistence while refining the interface.
4. Verify the result on the user's 1920×1200, 16:10 display and at embedded preview sizes of 1536×760, 1366×768, and 1024×800. The main controls and current panel must be reachable without browser zoom, horizontal scrolling, or viewport overlap. Also check Windows scaling at 100%, 125%, and 150% when implementing the desktop shell.
5. Exercise persona, power, module navigation, keyboard controls, and at least one safety-confirmation path. Check reduced motion and focus visibility.

## Design Priorities

- Give the active visualization the largest useful area; collapse supporting rails before shrinking the visualization.
- Prefer neutral sans typography, short labels, and strong hierarchy over decorative techno text.
- Implement one reusable visual-core component and state contract. Compose Core and System around the fixed gold core: a white-hot gold nucleus, dense amber/gold wire cage, broken circular rails, radial energy beams, and an independently rotating particle shell. Do not copy separate implementations that can drift.
- Treat `ME` / Memory as its own interactive knowledge graph, not a core-centered constellation. Use roughly 30–60 coloured nodes, a category legend, major labels, dense low-contrast relationship lines, and selectable nodes or clusters. Show only truthful local data or clearly marked sample data.
- Keep motion slow and ambient in idle states. Use faster motion only as feedback for listening, thinking, speaking, or an explicit user action.
- Provide manual and keyboard fallbacks for voice, clap, camera, gesture, and virtual-mouse controls.

## Delivery Check

Do not call a screen complete until text remains legible, bottom controls are visible, decorative layers cannot capture clicks, state labels are honest, and the result has been visually inspected from rendered screenshots.
