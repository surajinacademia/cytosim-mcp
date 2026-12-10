"""Local stdio tools for preparing a model, simulating it, and displaying its results."""

import argparse
import asyncio
import json
import os
from pathlib import Path
from typing import Any

from mcp import types
from mcp.server.fastmcp import FastMCP, Image

from .model import FilamentSpec
from .workflow import execute_run, prepare_run, run_directory, status_run


def create_server(root: Path) -> FastMCP:
    root = root.resolve()
    server = FastMCP(
        "Cytosim",
        instructions=(
            "Translate the user's description into the single passive 2D filament model. "
            "Use prepare to show the physical assumptions, units, resolved defaults, and exact "
            "configuration. Ask about incompatible requests instead of discarding them. "
            "When the user has requested a simulation, run it and then call report. "
            "Display the trajectory GIF and length plot from the returned paths."
        ),
    )

    @server.tool()
    def prepare(spec: FilamentSpec) -> dict[str, Any]:
        """Prepare a new local run and return its config.cym, resolved parameters, and run_id.

        The model contains one initially straight filament along x in an unconfined 2D
        plane. Its ends are free and its contour length is fixed. Use {} for defaults.
        """
        return prepare_run(root, spec)

    @server.tool()
    async def run(run_id: str) -> dict[str, Any]:
        """Run the prepared model locally and wait for simulation and analysis. Then call report.

        Repeated calls use the same run. On failure, consult the error and logs in directory.
        """
        directory = run_directory(root, run_id)
        result = await asyncio.to_thread(execute_run, directory)
        if result["state"] == "failed":
            raise ValueError(f"Run {run_id} failed. {result['error']} Files: {directory}")
        return {**result, "directory": str(directory)}

    @server.tool()
    def status(run_id: str) -> dict[str, Any]:
        """Get the persisted state, parameters, and any error for this run."""
        directory = run_directory(root, run_id)
        return {**status_run(directory), "directory": str(directory)}

    @server.tool()
    def report(run_id: str) -> types.CallToolResult:
        """Display the completed run, including its animation, length plot, CSV and native files."""
        directory = run_directory(root, run_id)
        result = status_run(directory)
        if result["state"] != "complete":
            raise ValueError(f"Run is {result['state']}. {result.get('error', 'Call run first.')}")
        files = [
            "config.cym",
            "objects.cmo",
            "properties.cmp",
            "messages.cmo",
            "manifest.json",
            "length.txt",
            "points.txt",
            "length.csv",
            "length.png",
            "trajectory.gif",
            "trajectory.png",
            "stdout.log",
            "stderr.log",
        ]
        data = {
            "run_id": run_id,
            "measurements": result["measurements"],
            "artifacts": {name: str(directory / name) for name in files},
        }
        return types.CallToolResult(
            structuredContent=data,
            content=[
                types.TextContent(type="text", text=json.dumps(data)),
                Image(path=directory / "trajectory.png").to_image_content(),
                Image(path=directory / "length.png").to_image_content(),
                Image(path=directory / "trajectory.gif").to_image_content(),
            ],
        )

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runs-dir",
        type=Path,
        default=Path.cwd() / "runs",
        help="Parent directory for saved runs (default: ./runs).",
    )
    args = parser.parse_args()
    os.environ.setdefault("MPLCONFIGDIR", str(args.runs_dir.resolve() / ".matplotlib"))
    create_server(args.runs_dir).run(transport="stdio")


if __name__ == "__main__":
    main()
