# Cytosim MCP

Describe a cytoskeletal system and your agent can run it in [Cytosim](https://gitlab.com/f-nedelec/cytosim). This Model Context Protocol (MCP) server lets the agent look up the physics supported by your installation, generate a native `config.cym`, and show you the simulated motion and measurements.

> Arrange twelve actin filaments around a ring. Connect each neighbor with a myosin motor. What happens to the plus ends when the motors walk? Show the same ring with the motors switched off.

![Two Cytosim trajectories at the same scale. Walking myosin pulls the actin plus ends inward into a pinwheel. The ring with stationary myosin keeps its initial shape.](docs/images/pinwheel.gif)

Both rings start with the same twelve crossings linked by myosin. Over 2 simulated seconds, walking motors bring the actin plus ends closer to the center. Their mean distance falls from **2.16 to 1.24 µm**. With motor speed set to zero it stays at **2.16 µm**. This original example uses a prescribed starting ring, free filament ends and zero thermal noise. [Watch the MP4](docs/images/pinwheel.mp4) · [Model declarations](src/cytosim_mcp/skills/cytosim-physics/examples/pinwheel.cym)

## Install and connect

From the checkout on macOS or Linux, install Cytosim, the MCP server and the matching source reference.

```sh
conda create --yes --override-channels -c conda-forge --prefix ./.runtime python=3.11 cytosim=1.0.5 pip
./.runtime/bin/python -m pip install -e .
./.runtime/bin/python -m cytosim_mcp.catalog --install-reference
```

Add the server to your MCP client's stdio configuration, replace both paths with your checkout's absolute paths, and reconnect.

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

## Try it

Paste the ring prompt above into your connected client. The agent can call `discover` with `{"query":"pinwheel","category":"example","dimension":2}` to get the runnable settings and expected measurements. The bundled skill at `cytosim://skill` helps the agent map other physics questions to Cytosim objects and check the results. [Companion skill](src/cytosim_mcp/skills/cytosim-physics/SKILL.md)

To reproduce the side-by-side movie, put FFmpeg with the `libx264` encoder on your path and run the command below. It executes both simulations through MCP and saves the GIF, MP4, per-frame distances and native runs under `runs/pinwheel/`.

```sh
./.runtime/bin/python -m examples.pinwheel
```

For a simpler starting point, ask *“Simulate a 5 µm flexible filament for one second. Show me how it bends and plot its contour length over time.”* The native runner also accepts multi-object declarations in 2D and 3D. [Tools, supported inputs and outputs](docs/reference.md) · [Cross-client tests](evals/README.md)

## License

The wrapper and original examples use BSD-3-Clause. Cytosim is installed separately under its own license. [License](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
