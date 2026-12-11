# Cytosim MCP

Describe the cytoskeletal physics you want to simulate. Cytosim MCP connects an agent to a local Cytosim installation through the Model Context Protocol (MCP). The agent can look up what the installed build supports, write a native `config.cym`, run it, and return measurements and a movie from the saved coordinates. The server uses stdio on macOS and Linux.

## Try the companion skill

> Start two free actin filaments pointing in opposite directions. Put a two-headed myosin between them, with one head on each filament. Show me the motion and check whether both heads walk toward their plus ends.

The bundled **cytosim-physics** skill connects that request to a short runnable example. A client can open `cytosim://skill` through MCP, or an agent can read [SKILL.md](src/cytosim_mcp/skills/cytosim-physics/SKILL.md) directly from the checkout.

For this request, call `discover` with:

```json
{"category": "example", "query": "myosin bridge", "dimension": 2}
```

Pass the selected entry's `example_arguments` to `prepare_native`, then use the returned `run_id` with `run` and `report`. The example uses two 2.4 µm filaments, a motor attached at both centers, and a 0.1 s run. Thermal noise, spontaneous binding and detachment are off so the direction of stepping can be checked directly. [Example declarations](src/cytosim_mcp/skills/cytosim-physics/examples/actin-myosin.cym)

Verify attachment and stepping separately. In `measurements.csv`, expect one myosin bridging distinct filaments in all 11 frames. In `couples.txt`, both attached filament IDs should stay distinct, and each head's coordinate along its own filament should increase. The skill maps these measurements back to the native report definitions. Use `read_run` to read either file directly over MCP.

### Other experiments

> Simulate one flexible filament with a fixed contour length of 5 µm in 2D for 1 s. Start it straight along x, use seed 1, save a frame every 0.05 s, and show me the motion and the length over time.

With the server connected, the agent calls `prepare` to translate the request into parameters and an inspectable configuration. It calls `run` to execute the requested simulation, then `report` to display the results. You can change a parameter in a follow-up and keep both runs.

For a multi-object example, give the agent [the sliding-filament experiment](evals/prompts/actomyosin-live.md). It specifies two free antiparallel actin filaments, five myosins and three passive crosslinkers. Each complex initially bridges the filaments. The motor heads walk toward the plus ends, the complexes can detach and rebind, and thermal forces move and bend the filaments. The observables include both centerlines, contour lengths, molecular positions, and the number of complexes bridging distinct filaments.

## Install and connect

From the checkout, create a dedicated environment with the supported Cytosim release and install its matching source reference.

```sh
conda create --yes --override-channels -c conda-forge --prefix ./.runtime python=3.11 cytosim=1.0.5 pip
./.runtime/bin/python -m pip install -e .
./.runtime/bin/python -m cytosim_mcp.catalog --install-reference
```

Register the server with a stdio-capable MCP client. Use the absolute paths for this checkout on the machine that will run Cytosim. For clients that accept a JSON server definition:

```json
{
  "mcpServers": {
    "cytosim": {
      "command": "/absolute/path/to/cytosim-mcp/.runtime/bin/cytosim-mcp",
      "args": ["--runs-dir", "/absolute/path/to/cytosim-mcp/runs"]
    }
  }
}
```

For a CLI that accepts a command and arguments, pass the same values. For example, from the checkout, `codex mcp add cytosim -- "$PWD/.runtime/bin/cytosim-mcp" --runs-dir "$PWD/runs"` registers the server with Codex. Reconnect the client to load the tools and skill resource.

Simulation files live on the MCP server's machine. The server also returns the snapshot and animated GIF as MCP image content. Installing FFmpeg with the `libx264` encoder on the server's PATH adds an MP4 file.

## Discover this build

Clients with an MCP resource browser can open `cytosim://capabilities` for the installed build and its catalog.

Cytosim is developed upstream on GitLab. This repository contains the MCP wrapper, the companion skill and its examples. The skill includes a map of the upstream parser, filament properties, motor mechanics and reports. [Upstream Cytosim repository](https://gitlab.com/f-nedelec/cytosim) · [Version-matched source distribution](https://pypi.org/project/cytosim/1.0.5/)

`discover` reports the installed executable's dimension, version, binary hash and compile flags. Search by physical concept such as `prebound myosin`, by a native parameter such as `branch_angle`, or browse the catalog by category. The index covers object and activity types, commands, shapes, placement, parameters, creation options, reports, and exported Python symbols. Each entry identifies its evidence. Native source entries can have compile guards or object-specific prerequisites.

`read_reference` searches and pages through the matching upstream source distribution, including text outside the index. Pass a returned source path or `path:line` to inspect the parser, a property definition or a report's columns. The installation command verifies the source archive against its SHA-256 and saves it in the runtime. To set up offline, pass `--archive FILE` with the 1.0.5 source archive.

`discover(category="execution", dimension=2)` lists the declaration types, fields and shapes accepted by the managed runner. It supports literal `set` and `new` statements for common object species in 2D and 3D. The server controls the integration schedule, reports and output files. Some Cytosim features, including general scripts and other object families, are available for reference only. The native renderer displays fibers and couples, projects 3D scenes onto xy and records visualization coverage in the result.

## Single-filament shortcut

One passive filament starts straight, centered at the origin, pointing along +x in a viscous fluid. Its ends are free. Thermal forces make it move and bend, while its contour length stays fixed. The reference space exerts no wall force. The model has two dimensions, zero growth and shrinkage, and no binding partners.

| Input | Meaning | Default |
| --- | --- | ---: |
| `length_um` | Filament contour length | 5 µm |
| `rigidity_pn_um2` | Bending rigidity | 0.1 pN µm² |
| `segmentation_um` | Target distance between model points | 0.25 µm |
| `viscosity_pa_s` | Fluid viscosity | 0.02 Pa s |
| `thermal_energy_pn_um` | Thermal energy, with zero disabling thermal motion | 0.0042 pN µm |
| `duration_s` | Total simulated time | 1 s |
| `time_step_s` | Time per integration step | 0.005 s |
| `sample_interval_s` | Time between saved frames, including both endpoints | 0.05 s |
| `seed` | Cytosim random seed | 1 |

These defaults define a demonstration. Supply material properties for a particular filament. The sampling interval must contain whole integration steps and must divide the duration. The first version supports up to 201 saved frames, 50,000 steps and 128 segments.

## Tools and outputs

| Tool | Input | Result |
| --- | --- | --- |
| `discover` | Words, category, dimension and page | Build-specific capabilities, source locations, or runnable examples and their checks |
| `read_reference` | Source path and/or literal search text | Numbered lines from the matching release |
| `prepare_native` | Native declarations, dimension, physical settings, timing and seed | Inspectable configuration and run ID |
| `prepare` | `spec` object, or `{}` as the spec for the defaults | A new run ID, resolved parameters, configuration text and directory |
| `run` | Run ID | Final state, quantities measured, or diagnostic. A repeat call preserves the run. |
| `status` | Run ID | Saved state and errors, including after a client reconnects |
| `report` | Completed run ID | Measurements, artifacts and available inline images or animation |
| `read_run` | Run ID, text artifact name and page | Configuration, resolved properties, numerical data or diagnostics |

Every run has its own directory. For native systems, `measurements.csv` gives counts and attachment states by species at each time. The native movie marks plus ends, shows free and bound complexes, and connects bound heads when the reports resolve both positions. For the single-filament shortcut, the dashed line marks the initial shape, and `length.csv` contains two contour lengths. One comes from Cytosim's filament report. The other sums the distances between successive model points. Both must agree with the requested length within the larger of 0.000001 µm and 0.001% of the requested length.

The directory also contains the binary trajectory (`objects.cmo`), resolved properties, raw reports, logs, and a manifest with the input, seed, binary fingerprint and execution state. To replay a run directly, copy its `config.cym` into an empty directory and use `sim2D` or `sim3D` from the same environment with the seed recorded in the manifest.

## Development

```sh
./.runtime/bin/python -m pip install -e '.[dev]'
./.runtime/bin/python -m pytest -q
./.runtime/bin/ruff check src tests
./.runtime/bin/python -m build
```

The integration test starts a real stdio MCP client and server, verifies the returned artifacts, and compares both raw reports with a separate Cytosim run using the same configuration and seed.

The [agent capability tests](evals/README.md) include live actin–myosin runs by Sol, Terra, Claude and Gemini, with a shared prompt and an independent check of their native outputs.

## Licenses

The original wrapper is distributed under BSD-3-Clause. Cytosim is installed separately. The notices, license texts and tested runtime inventory are included in the source distribution. [Wrapper license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
