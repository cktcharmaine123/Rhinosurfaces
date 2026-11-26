# Project memory

## Product intent & audience

- Rhino 3D (Rhino 8) users running Python 3 scripts via the built-in ScriptEditor.
- Goal: generate surfaces from starting curves with controlled geometric continuity (G0/G1/G2), assisted by an AI agent (Gemini API) that advises on settings rather than directly constructing geometry.
- Audience likely includes CAD designers / surface modelers familiar with Rhino workflows.

## Brand personality & voice

- Technical and instructional; concise explanations of CAD geometry constraints.
- Pragmatic tone: distinguishes what the script can do (lofting, blending) from inherent geometric limitations (curves alone can't define G1/G2 to neighboring surfaces).

## Visual design & UX direction

- Not a visual/web UI project; interaction model is Rhino script execution and command-line prompts.
- Workflow surfaced to user: ordered curve selection → lofting; existing surface edges → G0/G1/G2 blending; optional Gemini advisory input.
- Recommendations include verifying results with Rhino's native **EdgeContinuity** command.

## Decisions, constraints & rationale

- Uses `rhinoscriptsyntax` and `Rhino.Geometry` per user request.
- Target: Rhino 8 Python 3 ScriptEditor (not IronPython / Rhino 7).
- Gemini API acts as an advisor (recommends parameters/settings); Rhino performs actual geometry construction — keeps AI non-authoritative over geometry.
- G1/G2 matching requires neighboring surface edges, not curves alone; script includes edge-blend workflow for continuity, plus curve lofting as a separate path.
- Created file: `rhino_ai_surfaces.py`.
- Python syntax verified; Rhino runtime execution and live Gemini API calls untested.

## Open questions & assumptions

- Which Gemini model / endpoint and API-key handling approach to use.
- What specific surface parameters Gemini should recommend (loft types, blend tolerances, edge matching options, etc.).
- Whether user wants batch/automated curve selection or interactive picking each run.
- Error-handling expectations for failed Gemini calls or invalid curve selections.
- Whether additional continuity levels or surface analysis tools (zebra, curvature analysis) should be integrated.