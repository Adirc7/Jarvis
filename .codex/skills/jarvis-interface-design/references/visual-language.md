# Jarvis Visual Language

## Typography

Use `Inter`, `Segoe UI Variable`, `Segoe UI`, or the system sans stack. Favor weights 400 and 500. Use slight positive tracking only for the `JARVIS` wordmark, compact telemetry labels, and small uppercase kickers. Avoid a techno font across ordinary UI copy.

## Palette

- Canvas: `#02060b`, `#050a12`, `#0a111b`
- Raised surface: `#0b1521` to `#101c2a`
- Primary text: `#edf3f8`
- Secondary text: `#91a1b2`
- Structure: blue-grey borders at 14–28% opacity
- Status cyan: `#35d8ff`
- Safe/live mint: `#52edb2`
- Core amber: `#ffad36`, used as a controlled halo rather than a full-page wash
- Warning: `#ffbc4c`; destructive: `#ff667d`

## Shared 3D Core

The core is a luminous gold energy system, not a flat neon button or a pale silver globe.

- Nucleus: a small white-hot gold center with a bright cream highlight and tight amber/orange bloom.
- Wire cage: a dense amber/gold spherical lattice around the nucleus. Keep the mesh legible instead of filling it with a solid glow.
- Circular rails: several thick, broken gold rings or arcs at different angles and radii. Their gaps and varied widths should create an engineered, asymmetrical silhouette.
- Radial beams: approximately 10–16 deterministic energy rays of varied length and thickness, extending beyond the cage without obscuring labels or controls.
- Particle shell: roughly 60–80 gold, amber, and occasional white particles in an irregular outer envelope. Rotate this shell independently from the cage and rails.
- Envelope: roughly 360–430 × 260–320 px on a standard desktop panel; scale the entire group together for compact layouts.
- State: place `READY`, `LISTENING`, `THINKING`, or `SPEAKING` in a compact pill below the core. Do not print the state across the nucleus.
- Decoration must use `pointer-events: none`; the intentional core control may remain interactive.

Treat this as one reusable component with state inputs for lifecycle, interaction, and severity. Use layered rotation rather than spinning the entire object as one disc: the cage, broken rails, and particle shell should move on independent, slow cycles, with a restrained speed increase for thinking or speaking. Persona colour is limited to labels or another restrained secondary accent; the gold identity remains fixed for Jarvis and Friday.

System uses the core as the processing center, with pipeline stages arranged around or below it. News may reuse the same spatial depth and ambient particles around a globe without copying the core literally.

## ME / Memory Knowledge Graph

Memory is an interactive node-link knowledge graph, not a core-centered constellation.

- Show roughly 30–60 coloured nodes at desktop size, grouped into meaningful categories such as profile, languages, projects, study, recent context, and system concepts.
- Include a compact category legend and keep category colours stable across navigation and inspection states.
- Label the major hubs and the most useful secondary nodes. Reduce or hide minor labels before allowing them to collide.
- Use dense but low-contrast relationship lines so clusters remain visible without turning the graph into a bright web. Highlight only the selected node, cluster, and directly relevant paths.
- Support node or cluster selection, with the context panel explaining the selected item's source, retention, and privacy meaning.
- Visualise only real local memory or clearly marked sample data. Never imply a semantic relationship, stored fact, or live connection that the system does not actually have.
- Keep the graph pannable or draggable when implemented, keyboard reachable, and usable with reduced motion. Do not require WebGL when SVG, Canvas, or CSS provides adequate performance.

## Screen Architecture

- Top bar: identity, truthful readiness indicators, persona/language switch, audio, focus/fullscreen, settings.
- Adaptive left rail: current modules first, near-term milestones next, later modules last. Collapse to icons or short labels on narrower screens.
- Main stage: the active visualization or task content.
- Context area: capability truth, selected-item detail, or safety explanation; hide it before compressing the main stage.
- Persistent command surface: typing, push-to-talk, and explicit action status.

Core, Memory, System, Diagnostics, Controls, Study, News Map, Research, Tools, and Settings are modules inside one application, not separate visual products.

Capability badges use `VERIFIED`, `EARLY SLICE`, `FOUNDATION`, `PLANNED`, or `ERROR` after repository revalidation. Reserve `ONLINE`, `READY`, and `LIVE` for current runtime state, not roadmap completion.

## Motion and Input

- Idle cage, rail, and particle-shell movement should use independent slow cycles (12–35 seconds per cycle).
- Listening may pulse; thinking may accelerate an orbit; speaking may add a soft luminance response.
- Dormant mode dims and desaturates instead of hiding the UI.
- Honor `prefers-reduced-motion`.
- Maintain keyboard navigation: arrows may change modules and Space may toggle power only when focus is not inside a button or text input.
- Clap, camera gestures, and virtual mouse are opt-in simulated controls until their real streams are connected. Always show their current state and a manual fallback.

## Responsive Acceptance Criteria

- The user's physical display is 1920×1200 (16:10), but Codex and desktop chrome reduce the usable viewport. Design for the viewport, not the panel model.
- Use a host-height shell: `100dvh` when standalone and `100%` when embedded. Prefer rows equivalent to `auto minmax(0, 1fr) auto`, set `min-height: 0` on nested grid/flex regions, and scroll only the active content region.
- At 1920×1200, 1536×760, and 1366×768, all primary controls and the command surface fit without page zoom.
- At 1024×800, collapse the context rail and shorten secondary copy before reducing touch targets.
- Avoid fixed-height layouts that push the command surface below the viewport.
- No horizontal overflow. Maintain 44 px targets for touch/coarse pointers.
- Keep the visualization centered and uncropped; scale the full orbital group together rather than shrinking only its sphere.
