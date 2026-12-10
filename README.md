# Cytosim MCP

Describe a single filament to an MCP agent, run it with Cytosim, and inspect how it moves. The server writes a native `config.cym`, measures the filament at each saved time, and returns a length plot, a trajectory animation, and the underlying data. Simulation and rendering run locally on macOS or Linux.

## Try it

> Simulate one flexible filament with a fixed contour length of 5 µm in 2D for 1 s. Start it straight along x, use seed 1, save a frame every 0.05 s, and show me the motion and the length over time.

With the server connected, the agent calls `prepare` to translate the request into parameters and an inspectable configuration. It calls `run` to execute the requested simulation, then `report` to display the results. You can change a parameter in a follow-up and keep both runs.

## Install and connect

From the checkout, create a dedicated environment and install the wrapper:

```sh
conda create --yes --override-channels -c conda-forge --prefix ./.runtime python=3.11 cytosim=1.0.5 pip
./.runtime/bin/python -m pip install -e .
```

Configure your MCP client to launch the absolute path to `.runtime/bin/cytosim-mcp` over stdio. Pass `--runs-dir` and an absolute directory for results. The default is `runs/` under the server's working directory. For a user-wide Codex registration, run this from the checkout:

```sh
codex mcp add cytosim -- "$PWD/.runtime/bin/cytosim-mcp" --runs-dir "$PWD/runs"
```

In a trusted Codex project, you can instead set the same command and arguments under `[mcp_servers.cytosim]` in the project's `.codex/config.toml`. Open a new chat in that project after connecting the server.

## Physical model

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
| `prepare` | `spec` object, or `{}` as the spec for the defaults | A new run ID, resolved parameters, configuration text and directory |
| `run` | Run ID | Final state, quantities measured, or diagnostic. A repeat call preserves the run. |
| `status` | Run ID | Saved state and errors, including after a client reconnects |
| `report` | Completed run ID | Inline animation, final frame and length plot, with local paths to the table, images and native files |

Every run has its own directory. Open `trajectory.gif` to see the saved centerlines with equal axis scales. The dashed line marks the initial shape. Playback uses 100 ms per frame and labels each frame with simulation time. `length.csv` contains time in seconds and two contour length measurements in micrometers. One comes from Cytosim's filament report. The other sums the distances between successive model points. Both must agree with the requested length within the larger of 0.000001 µm and 0.001% of the requested length.

The directory also contains the binary trajectory (`objects.cmo`), properties, raw text reports, logs, and a manifest with the input, seed, binary fingerprint, execution state and measured errors. Cytosim 1.0.5's conda package supplies the simulation executable. The generated configuration requests the two reports during the simulation. To replay the default run directly, copy just `config.cym` into an empty directory and run `sim2D random_seed=1 config.cym` from the activated environment. For a different seed, use the command in the configuration comment.

## Development

```sh
./.runtime/bin/python -m pip install -e '.[dev]'
./.runtime/bin/python -m pytest -q
./.runtime/bin/ruff check src tests
./.runtime/bin/python -m build
```

The integration test starts a real stdio MCP client and server, verifies the returned artifacts, and compares both raw reports with a separate Cytosim run using the same configuration and seed.

## Licenses

The original wrapper is distributed under BSD-3-Clause. Cytosim is installed separately. The notices, license texts and tested runtime inventory are included in the source distribution. [Wrapper license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
