# Cytosim 1.0.5 object reference for the native-authoring trial

This is a small, hand-curated reference for this evaluation. The installed MCP currently exposes a single-filament interface. This reference is supplied only in the grounded native-authoring condition. Units in a native configuration are seconds, micrometers and piconewtons.

| Native construct | Meaning |
| --- | --- |
| `set fiber NAME { … }` | Define a filament species. `activity = none` is passive. `rigidity` is bending rigidity and `segmentation` is target segment length. |
| `new NAME { … }` | Create an object. For a straight filament, `length` is its contour length. `position = X Y` places its center. `direction = X Y` is a vector pointing from the minus end to the plus end. |
| `set hand NAME { … }` | Define one attachment head. `binding = rate, range` and `unbinding = rate, force_scale` specify association and dissociation. The token `inf` for the force scale gives force-independent detachment. |
| `activity = move` | A walking hand uses a signed `unloaded_speed` and a positive `stall_force`. Positive speed moves toward the plus end. The default hand binds without stepping. |
| `set couple NAME { … }` | Define a two-headed complex. `hand1` and `hand2` reference previously defined hands. `stiffness` describes its spring and `diffusion` describes its free diffusion. |
| `new COUNT NAME` | Create that many instances of a previously defined species. |

Use newlines or semicolons between assignments within a block. The evaluator checks the engine's resolved properties and initial object reports. Chemistry, motion after two steps, and binding events are stochastic; these short runs assess configuration fidelity.
