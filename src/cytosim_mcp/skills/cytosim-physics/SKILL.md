---
name: cytosim-physics
description: Use Cytosim MCP to translate a description of cytoskeletal physics into native simulation settings, find runnable examples for the installed build, and verify the result against native measurements.
---

# Cytosim physics

Start with what the user wants to observe. A fixed filament can bend while its contour length stays constant. Two filaments can move together while a motor remains attached to only one. These questions call for different measurements.

## Find a runnable model

Use `discover` with the user's physical terms and the requested dimension. For “a myosin bridges two antiparallel actin filaments,” call it with `{"query":"myosin bridge","category":"example","dimension":2}`. The matching entry includes its physical assumptions, `example_arguments` ready for `prepare_native`, and a check on the output. For a single filament, try `{"query":"fixed filament","category":"example"}`.

Adapt the example to the user's system. Preserve polarity, boundary forces, units, kinetics and initial attachment state when those are specified. For example, a motor that starts bound and one that must first bind from solution answer different questions. State any example assumption that materially affects the requested observable. When no example matches, search the `guide` and `parameter` categories and consult `discover(category="execution", dimension=…)` for the declarations accepted by this runner.

Pass the chosen `example_arguments` or its adapted version to `prepare_native`. The returned `config` contains the complete native configuration, including the integration schedule. For a requested simulation, pass its `run_id` to `run` and `report`. A native diagnostic can identify an ignored field or a setting specific to another dimension. Use it to correct the declaration while preserving the intended physics.

## Worked example and verification

The [motor-bridge example](examples/actin-myosin.cym) starts two straight, free-ended, 2.4 µm actin filaments 0.02 µm apart with opposite polarities. A two-headed motor initially connects their centers. Both heads walk toward their own filament's plus end. Thermal noise, spontaneous binding and detachment are switched off to isolate motor stepping. These are demonstration choices.

Use `read_run` with the run ID and the artifact `name`. For this example:

- **Geometry.** In the first frame of `points.txt`, follow the centerline points in their saved order, from minus to plus. The lower filament should point right and the upper one left. In `measurements.csv`, the two actin filaments should have a combined contour length of 4.8 µm.
- **Attachment.** In the myosin rows of `measurements.csv`, check `bridging_distinct_fibers`. Expect one at the start and end of this short, detachment-free run. In `couples.txt`, verify that both head attachment IDs are nonzero and refer to different filaments.
- **Stepping.** Compare the first and last rows for the same motor in `couples.txt`. Each head's distance along its own filament (its abscissa) should increase. This tests walking direction even when the filaments themselves translate. Check `properties.cmp` for the resolved unloaded speed and stall force. The movie shows where the filaments and complexes were at the saved times.

For the single-filament shortcut, check `length_um` and `centerline_length_um` in `length.csv`. They measure contour length from the native filament report and from the distances between successive points, respectively. Choose a different observable when the user asks about growth, branching or another physical process.

## Where Cytosim defines the physics

Use the build and compile flags returned by `discover`. Use `read_reference` on a returned `path:line` to inspect the matching upstream release. The following paths are in Cytosim's source tree and can be opened through the MCP.

| Physical question | Upstream source |
| --- | --- |
| Which commands and geometry does this configuration accept? | `src/sim/parser.cc` and `src/sim/space_prop.cc` |
| How are filament rigidity, segmentation and confinement read? | `src/sim/fiber_prop.cc` |
| Where do binding kinetics, unloaded motor speed and force-dependent stepping come from? | `src/sim/hand_prop.cc`, `src/sim/hands/motor_prop.cc` and `src/sim/hands/motor.cc` |
| How are two heads paired and initially attached to specific filaments? | `src/sim/couple_prop.cc` and `src/sim/couple_set.cc` |
| What does each column of a native report mean? | Search `src/sim/simul_report.cc` for `reportFiberPoints` or `reportCoupleState`. |

The wrapper's `catalog.py` indexes native identifiers, `native.py` defines the execution interface, and `native_results.py` turns reports into measurements and movies. For development history, the upstream repository is on GitLab. For a result from this installation, the pinned release and the resolved run properties identify the applicable behavior. [Upstream Cytosim](https://gitlab.com/f-nedelec/cytosim) · [Cytosim 1.0.5 release](https://pypi.org/project/cytosim/1.0.5/)
