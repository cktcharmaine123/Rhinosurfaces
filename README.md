# Prompt-driven Rhino surface agent

Paste the entire `rhino_ai_surfaces.py` into **Rhino 8 ScriptEditor**, choose **Python 3**, and run it. It uses `rhinoscriptsyntax` and `Rhino.Geometry`; no additional Python packages or companion files are needed. Rhino 7/IronPython is not supported.

## Design workflow

1. Choose **CheckEngine** to run native geometry checks without adding document objects. It checks planar seams, kink rejection, G2 blends, perpendicular G1/G2 matching, closed-loop splitting, and surrounding patches with empty openings. A passing fixture is not a certificate for arbitrary geometry.
2. Choose **Design**. Select and name curves individually. Each curve has only two fitting preferences: **Use** or **PreserveClosely**. Press Enter when finished and optionally select reference surfaces.
3. Describe the shape using curve names. For example, explain that B should be an empty skylight opening and E should guide the transition. You no longer need to assign perimeter, opening, section, or limit roles yourself.
4. Choose G0/G1/G2, seam tolerances, an AI attempt limit, and preferred curve movement. The movement preference defaults to 1 mm converted to document units. It is not a rigid ceiling.
5. Choose **LocalFirst** or **DeepSeekDirectly** before construction. DeepSeekDirectly skips all initial local construction and requires consent to send geometry. LocalFirst tries alternatives and repairs seams first. The target is **three distinct alternatives**, not three duplicate copies. Unsupported arrangements may produce fewer alternatives.
6. Compare numbered surfaces **side by side**, with copied input curves and reference surfaces beside each candidate. Labels identify the interpretation and sampled-pass/draft status. The command history shows maximum sampled curve deviation.
7. Select a number to inspect its surfaces and references using Zebra, then choose **RefineThisOption**, **Choose**, or **Compare**. RefineThisOption asks for a new prompt about that specific candidate, even if it fails G1/G2. Choose brings it to its original location for final review. A revision requested during final review also targets that selected candidate.
8. Final **Accept** requires passing sampled checks, a completed Zebra command, and confirmation of the entire written brief. Otherwise the candidate can only be kept as **UNVERIFIED DRAFT**. Originals are never edited.

## Flexible fitting and interpretations

**Use** permits adjustments and treats a curve as a possible boundary, section, or shape guide. **PreserveClosely** uses half the fitting allowance of Use, but is not an exact or immutable constraint. All selected curves receive a sampled nearest-surface distance check, including those interpreted as guides.

Local trials increase the fitting allowance from the preferred movement through 2×, 4×, and 8×. Construction approximation uses this allowance independently of the requested seam-gap tolerance. G1 angle and G2 curvature thresholds are never automatically relaxed. The chosen result reports its actual maximum sampled curve deviation.

Local interpretations include surrounding a smaller closed loop, surrounding it through an intermediate loop, lofting through curves with Normal/Loose/Straight styles, spanning curves as patch edges, and planar nested-loop construction. Loop size is a heuristic, not a reliable understanding of the brief. Read the interpretation labels and inspect whether openings, transitions, and other prompt requirements are correct before accepting.

One connected **surface assembly** is required for a sampled pass. Several smoothly joined patches are allowed; a single NURBS patch is not required. References cannot bridge otherwise disconnected output patches. Flexible construction permits new exterior edges rather than requiring every exterior edge to coincide with an input boundary.

If direct interpretations produce no surfaces, the script tries separate boundary patches with local matching. Only if those also fail does it attempt simplified rebuilt supporting sections. For a lone open curve, a short offset section can form a spanning draft. Simplified supporting-section output always requires draft review; it is never automatically approved as satisfying the brief.

There is no honest guarantee that arbitrary invalid, degenerate, or incompatible curves can produce a surface, or that every arrangement admits G1/G2 continuity. If all construction paths fail, the script reports that explicitly rather than creating unrelated geometry to claim success.

## DeepSeek refinement

A key is unnecessary when a local candidate passes and you approve it. DeepSeekDirectly bypasses initial local construction. The initial AI stage proposes alternative interpretations; after you select **RefineThisOption**, refinement focuses only on that candidate and your new prompt, not whichever candidate has the best numeric score.

The chosen surface remains visible in its original position during refinement. Its sampled geometry, original curves, failed seam checks, and requested changes are sent as guidance. DeepSeek is instructed to preserve the selected form while repairing continuity and may reconstruct it when necessary. Only allowlisted JSON construction operations execute; the AI never executes Python or approves its own geometry.

Each successful request shows **Previous** and **Proposed revision** side by side. Inspect either with Zebra, then choose **UseRevision**, **KeepPrevious**, or **ReviseAgain**. UseRevision explicitly adopts the new version; the next prompt uses that adopted version. KeepPrevious rejects the proposal. ReviseAgain uses the retained version as its starting point.

After comparing, choose **ReviseAgain**, **ReviewCurrent**, or **BackToOptions**. Other original alternatives remain available within this running session; replacing the selected alternative does not replace them. ReviewCurrent offers normal acceptance or draft retention. Final acceptance still requires sampled checks and Zebra approval with original reference surfaces.

Failed API requests or invalid geometry do not replace the selected version. You can **Retry**, **ReviewCurrent**, or **BackToOptions**. When the revision request limit is reached, **Continue** authorizes another batch of potentially charged requests without discarding the current version. This also works when the initial alternative-generation attempt limit has already been reached. Session options live in memory, not across closing the script or Rhino; explicitly keep a draft before ending if you want a document copy.

Configure a DeepSeek API key as the operating-system user variable `DEEPSEEK_API_KEY`, then fully restart Rhino. Choose **CheckConnection** for a tiny optional JSON request with no geometry. The script never saves or prints the key. The default model is `deepseek-v4-pro`; use another supported model if necessary.

Geometry transmission requires explicit consent. The brief, sampled curves and references, sampled candidate geometry, plans, numeric reports, and revision feedback are sent. Do not send confidential models without authorization. API charges may apply. Working data stays in memory; no database is involved in this local Rhino workflow.

The configurable network timeout defaults to 180 seconds per connection/read step. A slow active response may take longer overall. One retry after a timeout requires approval; other network errors are not automatically retried. During initial generation, two consecutive unfinished responses stop automatic requests. Invalid plans, stalled generation, or the attempt limit also stop initial rebuilding and offer available alternatives. Selected-option refinement uses explicit Retry/Continue decisions instead of discarding the selected version.

## Supported construction tools and limits

- Normal, Loose, Tight, and Straight lofts.
- Two-to-four-edge patches and planar surfaces with nested holes.
- Segmented surrounding patches between an outer loop and opening, optionally through a transition loop.
- Native G0/G1/G2 edge blends.
- Control-net G0/G1/G2 matching of full natural edges of open, non-rational, untrimmed single-face NURBS patches. This is not Rhino's native MatchSrf command.
- Curve reversal, cubic rebuilding, normalized-parameter splitting, edge extraction, and interpolated supporting curves.

Closed-curve splitting normalizes a retained parameter-domain seam so N unique cuts produce N labelled pieces. Open curves produce N+1 pieces. Failures identify the operation and source curve.

Before each operation uses geometry, its curve and surface references are checked against the names actually created so far. Missing split pieces are reported as invalid construction instructions, not as tolerance or continuity failures. The message identifies the failed step and lists the available pieces; the script never silently substitutes another curve.

Initial generation sends the failed plan, actual curve/surface names, split-piece inventory, and a correction instruction back to DeepSeek within the existing attempt and stall limits. The design brief and interpretation are preserved. During selected-option refinement, missing-reference errors trigger up to two automatic correction requests, within the remaining request allowance. These requests may incur charges under the existing consent. If corrections still fail, Retry/ReviewCurrent/BackToOptions remain available and the selected surface is unchanged.

Surrounding patches require star-shaped projected loops; the opening may be tilted, but an optional transition loop must lie in the outer plane. The constructor does not solve every concave or multi-opening layout. Local interpretations omit restrictive section assignment and check all input curves against the resulting surfaces instead. DeepSeek can select another supported patch layout.

The agent cannot issue arbitrary commands, trim arbitrary geometry, edit originals, or invoke native MatchSrf. Trimmed, rational, closed, or periodic patches may not support control-net matching. Flat perpendicular planes cannot remain flat while becoming G1; matching bends their near-edge regions. Partial-edge overlaps need a different layout with full corresponding edges.

Budgets: 32 input curves, 16 reference objects, 40 operations per AI plan, and 24 output Breps. Budget limits prevent runaway construction; they are not a guarantee of success. Surfaces are not necessarily degree 3 in both directions.

## Numerical checks and visual review

G0 measures sampled positional gaps. G1 additionally measures tangent-plane angles. G2 additionally compares full ambient curvature tensors, not just curvature along the seam. Potential seams use bidirectional proximity samples; passing checks progress through 17, 65, and 257 samples. Internal seams use 257 samples, and curve fitting uses 129.

Disconnected output, unsupported seams, singularities, and nonfinite measurements fail. Opposite normal orientations are handled. Same-face periodic seams remain unverified. Exact topology, self-intersections, small defects between samples, dimensions, degree requirements, empty openings, and subjective prompt intent still need human review.

**Sampling is not a mathematical continuity certificate.** Zebra appearance can vary with the view, and a numerically continuous surface may still have unattractive reflections. Use Rhino's EdgeContinuity command where appropriate. Comparison Zebra is exploratory; final acceptance requires Zebra review in the original position, including original references.

Comparison surfaces, copied guides, copied references, and labels are removed on selection, revision, cancellation, or errors. The chosen output is retained in its original position and can be undone as one operation. No original object is moved, deleted, or modified.

## Verification status

Offline automated tests use geometry doubles and do not validate RhinoCommon bindings. They cover seam measurement, matching, acceptance gating, network feedback, closed/open splitting, flexible fitting, disconnected-output rejection, interpretation styles, progressive construction tolerance, missing curve/surface references, split-piece feedback, bounded correction requests, and preservation of the selected revision baseline.

The earlier perpendicular matching fixtures were reported passing in Rhino. New flexible interpretation construction, comparison previews, closed-loop splitting fixtures, actual Zebra interaction, and live DeepSeek refinement still require Rhino testing. This environment cannot run Rhino or exercise live API calls.

API reference: https://api-docs.deepseek.com/api/create-chat-completion
MatchSrf reference: https://docs.mcneel.com/rhino/8/help/en-us/commands/matchsrf.htm
