"""Local stdio tools for preparing a model, simulating it, and displaying its results."""

import argparse
import asyncio
import json
import os
from pathlib import Path
from typing import Any

from mcp import types
from mcp.server.fastmcp import FastMCP, Image

from .catalog import SKILL_DIR, reference
from .catalog import discover as find_capabilities
from .model import FilamentSpec
from .native import NativeSpec, execute_native, execution_surface
from .native import prepare_native as prepare_native_run
from .workflow import execute_run, prepare_run, run_directory, status_run


class CytosimServer(FastMCP):
    async def list_tools(self) -> list[types.Tool]:
        tools = await super().list_tools()
        for tool in tools:
            schema = tool.inputSchema.copy()
            fields = schema["properties"].copy()
            # Some clients present only the top-level schema to their model. Both
            # of our spec models contain only scalar fields, so inline them here.
            if "spec" in fields and "$ref" in fields["spec"]:
                ref = fields["spec"]["$ref"].removeprefix("#/$defs/")
                fields["spec"] = schema.pop("$defs")[ref]
            tool.inputSchema = {**schema, "properties": fields, "additionalProperties": False}
        return tools

    async def call_tool(self, name: str, arguments: dict[str, Any]):
        # FastMCP's generated argument model silently discards extra top-level
        # fields. A misplaced physical setting must be returned to the agent.
        for tool in await self.list_tools():
            if tool.name == name:
                fields = tool.inputSchema["properties"]
                unknown = arguments.keys() - fields.keys()
                if unknown:
                    hint = " Put all physical settings inside spec." if "spec" in fields else ""
                    raise ValueError(
                        f"Unknown arguments {sorted(unknown)}. Use {list(fields)}.{hint}"
                    )
                break
        return await super().call_tool(name, arguments)


def create_server(root: Path) -> FastMCP:
    root = root.resolve()
    server = CytosimServer(
        "Cytosim",
        instructions=(
            "Use discover to translate the user's physics into this installation's native "
            "objects and parameters. Search category='example' for runnable inputs and checks. "
            "The companion skill is at cytosim://skill. Use read_reference for exact syntax. "
            "For a system with multiple objects, prepare_native accepts native declarations "
            "and integration settings. For one fixed 2D filament, prepare is a shortcut. "
            "Use run and report to execute a prepared system and show its measured trajectory. "
            "Use read_run to inspect resolved properties, measurements or a native diagnostic. "
            "Surface material assumptions and ask about conflicting physical requirements."
        ),
    )

    @server.resource("cytosim://skill", mime_type="text/markdown")
    def physics_skill() -> str:
        """Use physical intent to select a runnable example and verify native measurements."""
        return SKILL_DIR.joinpath("SKILL.md").read_text(encoding="utf-8")

    @server.resource("cytosim://skill/examples/actin-myosin.cym", mime_type="text/plain")
    def motor_bridge_declarations() -> str:
        """Native declarations for the companion skill's two-filament motor example."""
        return SKILL_DIR.joinpath("examples", "actin-myosin.cym").read_text(encoding="utf-8")

    @server.resource("cytosim://capabilities", mime_type="application/json")
    def capabilities() -> str:
        """Installed build, discovery categories and source reference for this server."""
        overview = find_capabilities(limit=1)
        return json.dumps(
            {
                "build": overview["build"],
                "categories": overview["categories"],
                "reference": overview["reference"],
                "scope": overview["scope"],
                "discovery_tool": "discover",
                "skill": "cytosim://skill",
                "execution_category": "execution",
            }
        )

    @server.tool()
    def discover(
        query: str = "", category: str = "", offset: int = 0, limit: int = 12, dimension: int = 2
    ) -> dict[str, Any]:
        """Browse the installed build or search by physical concept, object or parameter.

        Start with an empty query for categories. Follow the returned pages and source
        paths. Category 'example' returns example_arguments for prepare_native and
        what to verify. Use category='execution' for the managed runner's accepted inputs.
        """
        if category == "execution":
            return execution_surface(dimension)
        return find_capabilities(query, category, offset, limit, dimension)

    @server.tool()
    def read_reference(
        path: str = "", query: str = "", offset: int = 0, limit: int = 20
    ) -> dict[str, Any]:
        """Browse the release source used for this installation. Search text or read a file.

        An empty path and query lists files. Supply a query to find matching lines.
        With a path and no query, offset is the zero-based starting line.
        """
        return reference(path, query, offset, limit)

    @server.tool()
    def prepare_native(spec: NativeSpec) -> dict[str, Any]:
        """Prepare a native model from set/new declarations for spaces, fibers and partners.

        Use discover for supported objects and syntax. Supply physical settings in spec.
        Call with {"spec": {"declarations": "set space ...", "duration_s": 1,
        "time_step_s": 0.001, "sample_interval_s": 0.05, "seed": 1}}. The server
        writes the initialization, integration schedule and native reports.
        Inspect the returned configuration and use run with the new run_id.
        """
        return prepare_native_run(root, spec)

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
        native = status_run(directory).get("kind") == "native"
        result = await asyncio.to_thread(execute_native if native else execute_run, directory)
        if result["state"] == "failed":
            raise ValueError(f"Run {run_id} failed. {result['error']} Files: {directory}")
        return {**result, "directory": str(directory)}

    @server.tool()
    def status(run_id: str) -> dict[str, Any]:
        """Get the persisted state, parameters, and any error for this run."""
        directory = run_directory(root, run_id)
        return {**status_run(directory), "directory": str(directory)}

    @server.tool()
    def read_run(run_id: str, name: str, offset: int = 0, limit: int = 50) -> dict[str, Any]:
        """Read lines from a saved configuration, resolved properties, native report, CSV or log.

        Use names returned by report, or config.cym, stdout.log, stderr.log, messages.cmo
        or manifest.json for an incomplete run. Offsets are zero-based.
        """
        from itertools import islice

        text_files = {
            "config.cym",
            "properties.cmp",
            "manifest.json",
            "messages.cmo",
            "stdout.log",
            "stderr.log",
            "length.txt",
            "length.csv",
            "points.txt",
            "fibers.txt",
            "couples.txt",
            "links.txt",
            "measurements.csv",
        }
        if name not in text_files or offset < 0 or not 1 <= limit <= 200:
            raise ValueError("Use a listed text filename, nonnegative offset and limit 1–200.")
        directory = run_directory(root, run_id)
        with (directory / name).open(encoding="utf-8", errors="replace") as stream:
            lines = list(islice(stream, offset, offset + limit + 1))
        return {
            "name": name,
            "offset": offset,
            "lines": [s.rstrip("\n") for s in lines[:limit]],
            "next_offset": offset + limit if len(lines) > limit else None,
        }

    @server.tool()
    def report(run_id: str) -> types.CallToolResult:
        """Display the completed run, including its animation, length plot, CSV and native files."""
        directory = run_directory(root, run_id)
        result = status_run(directory)
        if result["state"] != "complete":
            raise ValueError(f"Run is {result['state']}. {result.get('error', 'Call run first.')}")
        if result.get("kind") == "native":
            files = result["artifacts"]
            images = [name for name in ("trajectory.png", "trajectory.gif") if name in files]
        else:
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
            images = ["trajectory.png", "length.png", "trajectory.gif"]
        data = {
            "run_id": run_id,
            "measurements": result["measurements"],
            "artifacts": {name: str(directory / name) for name in files},
        }
        return types.CallToolResult(
            structuredContent=data,
            content=[
                types.TextContent(type="text", text=json.dumps(data)),
                *(Image(path=directory / name).to_image_content() for name in images),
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
