"""Measure and render a single 2D filament from Cytosim's saved frames."""

import csv
import math
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from PIL import Image


@dataclass
class _Frame:
    time: float
    rows: list[tuple[float, ...]] = field(default_factory=list)


def _read_report(
    path: Path, indices: tuple[int, ...], column_count: int, *, nullable: tuple[int, ...] = ()
) -> list[_Frame]:
    frames: list[_Frame] = []
    current = None
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            line = line.strip()
            if not line:
                continue
            if line.startswith("%"):
                words = line[1:].split()
                if words[:1] == ["time"]:
                    if current is not None:
                        raise ValueError(f"{path.name}:{line_number}: missing % end before frame")
                    try:
                        current = _Frame(float(words[1]))
                    except (ValueError, IndexError) as exc:
                        raise ValueError(f"{path.name}:{line_number}: invalid time") from exc
                elif words == ["end"]:
                    if current is None:
                        raise ValueError(f"{path.name}:{line_number}: unexpected % end")
                    frames.append(current)
                    current = None
                elif words and words[0].startswith("error"):
                    raise ValueError(f"{path.name}:{line_number}: {line}")
                continue
            if current is None:
                raise ValueError(f"{path.name}:{line_number}: data outside a frame")
            fields = line.split()
            if len(fields) != column_count:
                raise ValueError(f"{path.name}:{line_number}: expected {column_count} columns")
            try:
                row = tuple(float(fields[index]) for index in indices)
            except ValueError as exc:
                raise ValueError(f"{path.name}:{line_number}: invalid report data") from exc
            if not all(
                math.isfinite(value) or (index in nullable and math.isnan(value))
                for index, value in zip(indices, row, strict=True)
            ):
                raise ValueError(f"{path.name}:{line_number}: nonfinite report data")
            current.rows.append(row)
    if current is not None:
        raise ValueError(f"{path.name}: truncated frame at {current.time} s (missing % end)")
    if not frames:
        raise ValueError(f"{path.name}: no saved frames")
    return frames


def _check_times(frames: list[_Frame], expected: list[float], source: str) -> None:
    if len(frames) != len(expected):
        raise ValueError(f"{source}: found {len(frames)} frames, expected {len(expected)}")
    for frame, target in zip(frames, expected, strict=True):
        # The trajectory can store float32 times and the report can round to 6 decimals.
        if not math.isclose(frame.time, target, rel_tol=1e-7, abs_tol=5.1e-7):
            raise ValueError(f"{source}: reported time {frame.time} s, expected {target} s")


def _plot_lengths(
    path: Path, times: list[float], lengths: list[float], centerlines: list[float], target: float
) -> None:
    fig = Figure(figsize=(6.4, 3.6), dpi=120, facecolor="white", layout="constrained")
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    ax.plot(times, lengths, color="#12667a", linewidth=2, label="Cytosim report")
    ax.plot(times, centerlines, "o", color="#9f4b20", markersize=3, label="From model points")
    # Keep round-off in a constant length from filling the vertical axis.
    padding = 0.05 * target
    ax.set_ylim(
        min(min(lengths), min(centerlines), target) - padding,
        max(max(lengths), max(centerlines), target) + padding,
    )
    ax.set(
        xlabel="Simulation time (s)",
        ylabel="Contour length (µm)",
        title="Filament length over time",
    )
    ax.grid(axis="y", color="#d8dfe1")
    ax.legend(loc="upper right", frameon=False, fontsize=8)
    ax.spines[["top", "right"]].set_visible(False)
    fig.savefig(path, facecolor="white")


def _render_trajectory(
    directory: Path, shapes: list[list[tuple[float, float]]], times: list[float]
) -> None:
    fig = Figure(figsize=(5.0, 3.7), dpi=100, facecolor="white")
    canvas = FigureCanvasAgg(fig)
    fig.subplots_adjust(left=0.16, bottom=0.17, right=0.96, top=0.87)
    ax = fig.subplots()
    x, y = zip(*(point for shape in shapes for point in shape), strict=True)
    # One fixed camera with equal x/y scales preserves lengths and motion.
    aspect = 0.65
    width = 1.3 * max(max(x) - min(x), (max(y) - min(y)) / aspect)
    cx, cy = (max(x) + min(x)) / 2, (max(y) + min(y)) / 2
    ax.set(
        xlim=(cx - width / 2, cx + width / 2),
        ylim=(cy - width * aspect / 2, cy + width * aspect / 2),
        xlabel="x (µm)",
        ylabel="y (µm)",
    )
    ax.set_aspect("equal", adjustable="box")
    ax.grid(color="#e0e7e8", linewidth=0.7)
    ax.spines[["top", "right"]].set_visible(False)
    ax.plot(*zip(*shapes[0], strict=True), "--", color="#647479", label="Initial")
    (current,) = ax.plot([], [], color="#12667a", linewidth=2.8, label="Current")
    ax.legend(loc="upper right", frameon=False, fontsize=8)
    title = ax.set_title("")
    images = []
    for time, shape in zip(times, shapes, strict=True):
        current.set_data(*zip(*shape, strict=True))
        title.set_text(f"Single filament   ·   {time:.6g} s")
        canvas.draw()
        image = Image.frombytes("RGBA", canvas.get_width_height(), bytes(canvas.buffer_rgba()))
        # Palette frames keep peak memory bounded across up to 201 saved frames.
        images.append(image.convert("P", palette=Image.Palette.ADAPTIVE))
    image.save(directory / "trajectory.png")
    images[0].save(
        directory / "trajectory.gif",
        save_all=True,
        append_images=images[1:],
        duration=100,
        loop=0,
        disposal=2,
    )


def generate_results(
    run_dir: Path, expected_length_um: float, expected_times: list[float]
) -> dict:
    """Save a CSV, length plot, movie and final snapshot from the native reports."""
    # In the 2D inline reports, 'fiber' starts with class, ID and contour length;
    # 'fiber:points' puts ID, x and y in its first three columns.
    length_frames = _read_report(run_dir / "length.txt", (1, 2), 11)
    point_frames = _read_report(run_dir / "points.txt", (0, 1, 2), 4)
    _check_times(length_frames, expected_times, "length.txt")
    _check_times(point_frames, expected_times, "points.txt")
    times, lengths, centerline_lengths, shapes = [], [], [], []
    filament_id = None
    for length_frame, point_frame in zip(length_frames, point_frames, strict=True):
        if len(length_frame.rows) != 1:
            raise ValueError(f"length.txt: expected one filament at {length_frame.time} s")
        identity, length = length_frame.rows[0]
        if filament_id is None:
            filament_id = identity
        if identity != filament_id or any(row[0] != identity for row in point_frame.rows):
            raise ValueError(f"reports disagree on filament identity at {length_frame.time} s")
        if length <= 0 or len(point_frame.rows) < 2:
            raise ValueError(f"invalid filament length or centerline at {length_frame.time} s")
        shape = [(x, y) for _, x, y in point_frame.rows]
        curve_length = sum(math.dist(a, b) for a, b in pairwise(shape))
        if curve_length == 0:
            raise ValueError(f"zero-length centerline at {point_frame.time} s")
        times.append(length_frame.time)
        lengths.append(length)
        centerline_lengths.append(curve_length)
        shapes.append(shape)

    with (run_dir / "length.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("time_s", "length_um", "centerline_length_um"))
        writer.writerows(zip(times, lengths, centerline_lengths, strict=True))
    _plot_lengths(run_dir / "length.png", times, lengths, centerline_lengths, expected_length_um)
    _render_trajectory(run_dir, shapes, times)

    max_error = max(abs(length - expected_length_um) for length in lengths)
    curve_error = max(abs(s - expected_length_um) for s in centerline_lengths)
    tolerance = max(1e-6, 1e-5 * expected_length_um)
    return {
        "frame_count": len(times),
        "first_time_s": times[0],
        "last_time_s": times[-1],
        "min_length_um": min(lengths),
        "max_length_um": max(lengths),
        "max_abs_error_um": max_error,
        "tolerance_um": tolerance,
        "fixed_length_verified": max(max_error, curve_error) <= tolerance,
        "max_centerline_error_um": curve_error,
    }
