"""Reproduce the README movie from a checkout with python -m examples.pinwheel."""

import argparse
import asyncio
import csv
import math
import shutil
import subprocess
from pathlib import Path
from statistics import mean

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
from PIL import Image

from cytosim_mcp.native_results import _read_scenes
from evals.agent_client import request

ROOT = Path(__file__).resolve().parents[1]
ACTIN, TIP, MOTOR = "#54dfcd", "#ff8bd1", "#ffc350"


async def simulate(output):
    async def call(tool, arguments):
        reply = await request(output, "call", tool, arguments)
        if reply["isError"]:
            raise RuntimeError(f"{tool} failed: {reply}")
        return reply["structuredContent"]

    matches = await call("discover", {"category": "example", "query": "pinwheel", "dimension": 2})
    spec = matches["items"][0]["example_arguments"]["spec"]
    prepared = await call("prepare_native", {"spec": spec})
    run = await call("run", {"run_id": prepared["run_id"]})
    directory = Path(run["directory"])
    print(f"Native trajectory: {directory}", flush=True)
    times = [
        i * spec["sample_interval_s"]
        for i in range(1 + round(spec["duration_s"] / spec["sample_interval_s"]))
    ]
    frames, _ = _read_scenes(directory, times, 2)
    if any(len(f.fibers["actin"]) != 12 or f.bridges["myosin"] != 12 for f in frames):
        raise ValueError("The pinwheel lost a filament or a motor bridge.")
    return frames


def render(output, frames):
    fig = Figure(figsize=(7.2, 7.2), dpi=100, facecolor="black")
    canvas = FigureCanvasAgg(fig)
    ax = fig.add_axes((0, 0, 1, 1), aspect="equal")
    ax.set(xlim=(-3.55, 3.55), ylim=(-3.55, 3.55))
    ax.set_axis_off()
    fibers = LineCollection([], colors=ACTIN, linewidths=2.8, capstyle="round")
    ax.add_collection(fibers)
    (tips,) = ax.plot([], [], "+", ms=10, mew=2.1, color=TIP, zorder=4)
    (motors,) = ax.plot([], [], "o", ms=8.5, mec="black", mew=0.8, color=MOTOR, zorder=5)
    clock = ax.text(-3.26, 3.12, "", color="white", fontsize=13)
    ax.plot([2.25, 3.25], [-3.23, -3.23], color="white", lw=2, solid_capstyle="butt")
    ax.text(2.75, -3.1, "1 µm", ha="center", color="white", fontsize=12)

    images = []
    with (output / "tip-radii.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("time_s", "walking_mean_plus_end_radius_um"))
        for scene in frames:
            clock.set_text(f"{scene.time:.2f} s")
            shapes = scene.fibers["actin"]
            ends = [shape[-1] for shape in shapes]
            fibers.set_segments(shapes)
            tips.set_data(*zip(*ends))
            motors.set_data(*zip(*scene.couples["myosin", 2]))
            writer.writerow((scene.time, mean(math.hypot(x, y) for x, y in ends)))
            canvas.draw()
            rgba = Image.frombytes("RGBA", canvas.get_width_height(), bytes(canvas.buffer_rgba()))
            images.append(rgba.convert("RGB").quantize(colors=128))

    gif = output / "pinwheel.gif"
    images[0].save(gif, save_all=True, append_images=images[1:], duration=100, loop=0)
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-y",
            "-v",
            "error",
            "-ignore_loop",
            "1",
            "-i",
            str(gif),
            "-an",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(output / "pinwheel.mp4"),
        ],
        check=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "runs" / "pinwheel")
    output = parser.parse_args().output.resolve()
    if not shutil.which("ffmpeg"):
        parser.error("Install FFmpeg with libx264 to encode the MP4.")
    output.mkdir(parents=True, exist_ok=True)
    render(output, asyncio.run(simulate(output)))
    print(f"Wrote pinwheel.gif, pinwheel.mp4 and tip-radii.csv to {output}")
