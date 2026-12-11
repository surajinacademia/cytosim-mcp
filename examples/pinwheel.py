"""Reproduce the README comparison from a checkout with python -m examples.pinwheel."""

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
from matplotlib.lines import Line2D
from PIL import Image

from cytosim_mcp.native_results import _read_scenes
from evals.agent_client import request

ROOT = Path(__file__).resolve().parents[1]
ACTIN, TIP, MOTOR = "#23686b", "#8e3878", "#c57a12"


async def simulate(output):
    async def call(tool, arguments):
        reply = await request(output, "call", tool, arguments)
        if reply["isError"]:
            raise RuntimeError(f"{tool} failed: {reply}")
        return reply["structuredContent"]

    matches = await call("discover", {"category": "example", "query": "pinwheel", "dimension": 2})
    spec = matches["items"][0]["example_arguments"]["spec"]
    walking = "unloaded_speed = 0.65\n"
    if spec["declarations"].count(walking) != 1:
        raise ValueError("The pinwheel control requires one head species with speed 0.65 µm/s.")
    control = spec["declarations"].replace(walking, "unloaded_speed = 0\n")
    times = [
        i * spec["sample_interval_s"]
        for i in range(1 + round(spec["duration_s"] / spec["sample_interval_s"]))
    ]
    trajectories = []
    for label, declarations in [("Walking", spec["declarations"]), ("Stationary", control)]:
        prepared = await call("prepare_native", {"spec": {**spec, "declarations": declarations}})
        run = await call("run", {"run_id": prepared["run_id"]})
        directory = Path(run["directory"])
        print(f"{label} myosin: {directory}", flush=True)
        frames, _ = _read_scenes(directory, times, 2)
        if any(len(f.fibers["actin"]) != 12 or f.bridges["myosin"] != 12 for f in frames):
            raise ValueError(f"{label} run lost a filament or a motor bridge.")
        trajectories.append(frames)
    return trajectories


def render(output, trajectories):
    fig = Figure(figsize=(8.8, 4.9), dpi=100, facecolor="white")
    canvas = FigureCanvasAgg(fig)
    fig.text(0.05, 0.91, "Actin pinwheel", fontsize=21, weight="bold", color="#173238")
    clock = fig.text(0.95, 0.92, "", ha="right", fontsize=13, color="#31494d")
    handles = [
        Line2D([], [], linewidth=2.6, color=ACTIN, label="Actin filament"),
        Line2D([], [], ls="", marker="+", mew=1.8, color=TIP, label="Plus end"),
        Line2D([], [], ls="", marker="o", ms=5, color=MOTOR, label="Myosin"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=3, frameon=False, fontsize=10)
    panels = []
    for left, title in [(0.04, "Walking myosin"), (0.52, "Stationary myosin")]:
        ax = fig.add_axes((left, 0.18, 0.44, 0.62), aspect="equal")
        ax.set(xlim=(-3.55, 3.55), ylim=(-3.55, 3.55))
        ax.set_axis_off()
        ax.set_title(title, fontsize=14, color="#173238")
        fibers = LineCollection([], colors=ACTIN, linewidths=2, capstyle="round")
        ax.add_collection(fibers)
        (tips,) = ax.plot([], [], "+", ms=7, mew=1.7, color=TIP, zorder=4)
        (motors,) = ax.plot([], [], "o", ms=5, mec="white", mew=0.55, color=MOTOR, zorder=5)
        ax.plot([-3.35, -2.35], [-3.25, -3.25], lw=2, color="#35474c")
        ax.text(-2.85, -3.05, "1 µm", ha="center", fontsize=8, color="#35474c")
        metric = fig.text(left + 0.22, 0.12, "", ha="center", fontsize=11, color="#173238")
        panels.append((fibers, tips, motors, metric))

    images = []
    with (output / "tip-radii.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            ("time_s", "walking_mean_plus_end_radius_um", "stationary_mean_plus_end_radius_um")
        )
        for walking, control in zip(*trajectories, strict=True):
            clock.set_text(f"{walking.time:.2f} s")
            radii = []
            for scene, panel in zip((walking, control), panels, strict=True):
                fibers, tips, motors, metric = panel
                shapes = scene.fibers["actin"]
                ends = [shape[-1] for shape in shapes]
                radius = mean(math.hypot(x, y) for x, y in ends)
                fibers.set_segments(shapes)
                tips.set_data(*zip(*ends))
                motors.set_data(*zip(*scene.couples["myosin", 2]))
                metric.set_text(f"Mean plus-end radius   {radius:.2f} µm")
                radii.append(radius)
            writer.writerow((walking.time, *radii))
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
