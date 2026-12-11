# Cytosim MCP

This MCP lets you use [Cytosim](https://gitlab.com/f-nedelec/cytosim). It generates `config.cym`, runs the simulation and shows you the result.

> “Arrange twelve actin filaments around a ring. Link each pair of neighbors with myosin and show me how the pattern changes as the motors walk.”

![A single ring of actin filaments opens into a pinwheel as myosin walks toward the plus ends.](docs/images/pinwheel.gif)

*Actin filaments are turquoise, myosin motors are gold and plus ends are pink.*

[Video](docs/images/pinwheel.mp4) · [Model](src/cytosim_mcp/skills/cytosim-physics/examples/pinwheel.cym)

## Install and connect

You can point your agent to this repository and ask it to install the MCP, or follow the steps below.

On macOS or Linux, run these commands from the repository folder.

```sh
conda create --yes --override-channels -c conda-forge --prefix ./.runtime python=3.11 cytosim=1.0.5 pip
./.runtime/bin/python -m pip install -e .
./.runtime/bin/python -m cytosim_mcp.catalog --install-reference
```

Add this to your MCP client’s configuration. Replace both paths with your own absolute paths and reconnect.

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

## Example

Give your agent the prompt above. To make the video yourself, run the command below with FFmpeg and `libx264` installed.

```sh
./.runtime/bin/python -m examples.pinwheel
```

The results are in `runs/pinwheel/`.

[Companion skill](src/cytosim_mcp/skills/cytosim-physics/SKILL.md) · [Tools](docs/reference.md) · [Tests](evals/README.md)

## Credits and license

Cytosim was developed by François J. Nédélec, Dietrich Foethke, Cleopatra Kozlowski and [the other Cytosim contributors](THIRD_PARTY_NOTICES.md#cytosim-developers).

Cytosim MCP uses [BSD-3-Clause](LICENSE). Cytosim 1.0.5 uses [GPL-3.0-or-later](licenses/Cytosim.txt). [Third-party notices](THIRD_PARTY_NOTICES.md)
