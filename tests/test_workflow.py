import asyncio
import base64
import csv
import fcntl
import json
import os
import shutil
import subprocess
import sys
from io import BytesIO
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image

from cytosim_mcp.model import FilamentSpec
from cytosim_mcp.workflow import execute_run, prepare_run, run_directory, status_run


def test_preserve_changed_configuration(tmp_path):
    prepared = prepare_run(tmp_path, FilamentSpec())
    directory = run_directory(tmp_path, prepared["run_id"])
    path = directory / "config.cym"
    path.write_text("% manually edited\n")
    result = execute_run(directory)
    assert result["state"] == "failed"
    assert "changed" in result["error"]
    assert path.read_text() == "% manually edited\n"
    assert execute_run(directory) == result
    with pytest.raises(ValueError, match="run_id"):
        run_directory(tmp_path, "../elsewhere")


def test_interrupted_run_remains_inspectable(tmp_path):
    manifest = prepare_run(tmp_path, FilamentSpec())
    directory = Path(manifest["directory"])
    path = directory / "manifest.json"
    state = json.loads(path.read_text())
    state["state"] = "running"
    path.write_text(json.dumps(state))
    with (directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert status_run(directory)["state"] == execute_run(directory)["state"] == "running"
    assert status_run(directory)["state"] == "failed"


async def _stdio_run(root: Path):
    # Use the installed console entry point exactly as a desktop MCP client would.
    executable = Path(sys.executable).with_name("cytosim-mcp")
    parameters = StdioServerParameters(
        command=str(executable),
        args=["--runs-dir", str(root)],
        env={"MPLCONFIGDIR": os.environ.get("MPLCONFIGDIR", str(root / ".mpl"))},
    )
    async with (
        stdio_client(parameters) as (reader, writer),
        ClientSession(reader, writer) as client,
    ):
        await client.initialize()
        resources = await client.list_resources()
        overview = next(
            resource
            for resource in resources.resources
            if str(resource.uri) == "cytosim://capabilities"
        )
        doc = await client.read_resource(overview.uri)
        overview_data = json.loads(doc.contents[0].text)
        assert overview_data["reference"]["tool"] == "read_reference"
        skill = await client.read_resource(overview_data["skill"])
        assert skill.contents[0].mimeType == "text/markdown"
        tools = await client.list_tools()
        spec = next(tool for tool in tools.tools if tool.name == "prepare_native").inputSchema
        assert "declarations" in spec["properties"]["spec"]["properties"]
        misplaced = await client.call_tool("prepare", {"spec": {}, "seed": 77})
        assert misplaced.isError and "inside spec" in misplaced.content[0].text
        assert {tool.name for tool in tools.tools} == {
            "discover",
            "read_reference",
            "prepare_native",
            "prepare",
            "run",
            "status",
            "report",
            "read_run",
        }
        catalog = await client.call_tool("discover", {"query": "prebound", "limit": 1})
        assert not catalog.isError
        assert catalog.structuredContent["build"]["dimension"] == 2
        assert "attach1" in catalog.structuredContent["items"][0]["syntax"]
        surface = await client.call_tool("discover", {"category": "execution", "dimension": 2})
        assert "circle" in surface.structuredContent["space_shapes"]
        assert "disc" not in surface.structuredContent["space_shapes"]
        found = await client.call_tool(
            "discover", {"query": "myosin bridge", "category": "example"}
        )
        arguments = found.structuredContent["items"][0]["example_arguments"]
        declarations = await client.read_resource("cytosim://skill/examples/actin-myosin.cym")
        assert declarations.contents[0].text == arguments["spec"]["declarations"]
        native = await client.call_tool("prepare_native", arguments)
        assert not native.isError, native.content
        native_arg = {"run_id": native.structuredContent["run_id"]}
        native_run = await client.call_tool("run", native_arg)
        assert not native_run.isError, native_run.content
        movie = await client.call_tool("report", native_arg)
        assert not movie.isError, movie.content[:1]
        measured = movie.structuredContent["measurements"]
        assert measured["frame_count"] == 11
        assert measured["initial_bridges_by_species"]["myosin"] == 1
        assert measured["final_bridges_by_species"]["myosin"] == 1
        couples = await client.call_tool(
            "read_run", {**native_arg, "name": "couples.txt", "limit": 200}
        )
        motors = [
            line.split()
            for line in couples.structuredContent["lines"]
            if line.strip() and not line.lstrip().startswith("%")
        ]
        assert len(motors) == 11
        for row in motors:
            assert {row[5], row[7]} == {"1", "2"}
        assert all(float(motors[-1][i]) > float(motors[0][i]) for i in (6, 8))
        assert [item.mimeType for item in movie.content[1:]] == ["image/png", "image/gif"]
        data = await client.call_tool(
            "read_run", {**native_arg, "name": "measurements.csv", "limit": 1}
        )
        assert data.structuredContent["lines"][0].startswith("time_s,")
        assert data.structuredContent["next_offset"] == 1
        table = await client.call_tool("read_run", {**native_arg, "name": "measurements.csv"})
        actin_rows = [
            row
            for row in csv.DictReader(table.structuredContent["lines"])
            if row["species"] == "actin"
        ]
        assert len(actin_rows) == 11
        assert all(
            row["count"] == "2" and float(row["total_contour_length_um"]) == pytest.approx(4.8)
            for row in actin_rows
        )
        invalid = await client.call_tool("prepare", {"spec": {"number_of_filaments": 2}})
        assert invalid.isError
        edited = await client.call_tool("prepare", {"spec": {}})
        edited_arg = {"run_id": edited.structuredContent["run_id"]}
        (root / edited_arg["run_id"] / "config.cym").write_text("% changed\n")
        failed = await client.call_tool("run", edited_arg)
        assert failed.isError and "configuration has changed" in failed.content[0].text
        failed_status = await client.call_tool("status", edited_arg)
        assert failed_status.structuredContent["state"] == "failed"
        prepared = await client.call_tool(
            "prepare", {"spec": {"length_um": 4, "duration_s": 0.1, "seed": 13}}
        )
        assert not prepared.isError, prepared.content
        run_id = prepared.structuredContent["run_id"]
        arg = {"run_id": run_id}
        result = await client.call_tool("run", arg)
        assert not result.isError, result.content
        assert result.structuredContent["state"] == "complete", result.structuredContent
        status = await client.call_tool("status", arg)
        repeated = await client.call_tool("run", arg)
        assert status.structuredContent == repeated.structuredContent == result.structuredContent
        report = await client.call_tool("report", arg)
        assert not report.isError, report.content[:1]
        assert report.structuredContent["measurements"]["fixed_length_verified"]
        assert report.structuredContent["measurements"]["frame_count"] == 3
        assert all(Path(f).is_file() for f in report.structuredContent["artifacts"].values())
        assert [item.mimeType for item in report.content[1:]] == [
            "image/png",
            "image/png",
            "image/gif",
        ]
        for item in report.content[1:]:
            assert item.type == "image"
            with Image.open(BytesIO(base64.b64decode(item.data))) as image:
                if image.format == "GIF":
                    assert image.n_frames == 3
                image.verify()
        return root / run_id


def test_stdio_matches_direct_cytosim_run(tmp_path):
    directory = asyncio.run(_stdio_run(tmp_path))
    direct = tmp_path / "direct"
    direct.mkdir()
    shutil.copyfile(directory / "config.cym", direct / "config.cym")
    sim = Path(sys.executable).with_name("sim2D")
    subprocess.run(
        [os.fspath(sim), "random_seed=13", "config.cym"],
        cwd=direct,
        check=True,
        capture_output=True,
        timeout=30,
    )
    for filename in ("length.txt", "points.txt"):
        assert (directory / filename).read_bytes() == (direct / filename).read_bytes()
