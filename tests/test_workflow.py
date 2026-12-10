import asyncio
import base64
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
        tools = await client.list_tools()
        assert {tool.name for tool in tools.tools} == {"prepare", "run", "status", "report"}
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
