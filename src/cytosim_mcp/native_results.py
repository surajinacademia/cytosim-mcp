"""Visualize Cytosim's reported fibers, two-headed complexes and their attachment states."""

import csv
import math
import re
import shutil
import subprocess
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from PIL import Image

from .results import _check_times, _read_report

XY = tuple[float, float]
Species = tuple[str, str]
FIBER_COLORS = ("#186482", "#44844b", "#5c59aa", "#14858b", "#506582")
COUPLE_COLORS = ("#c06b13", "#b12e68", "#795caf", "#587416", "#90472a")
STATE_LABELS = ("Free", "One head bound", "Both heads bound")
STATE_MARKERS = ("o", "^", "o")


@dataclass
class Scene:
    time: float
    # All positions are reported xy coordinates, projected onto xy in a 3D simulation.
    fibers: dict[str, list[list[XY]]] = field(default_factory=lambda: defaultdict(list))
    contours: Counter = field(default_factory=Counter)
    bridges: Counter = field(default_factory=Counter)
    couples: dict[tuple[str, int], list[XY]] = field(default_factory=lambda: defaultdict(list))
    spans: dict[str, list[tuple[XY, XY]]] = field(default_factory=lambda: defaultdict(list))


def _properties(path: Path):
    # Output from Cytosim's property writer can contain display options spanning several lines.
    props = {}
    pattern = r"(?ms)^set\s+(\w+)\s+(\w+)\s*\{\s*(.*?)^\s*\}"
    for kind, name, body in re.findall(pattern, path.read_text()):
        attrs = dict(re.findall(r"(?m)^\s*(\w+)\s*=\s*([^;\n]*?)\s*;", body))
        props[kind, name] = attrs
    if not any(kind == "simul" for kind, _ in props):
        raise ValueError("Missing simul definition in properties.cmp")
    return props


def _read_scenes(directory: Path, times: list[float], dim: int):
    props = _properties(directory / "properties.cmp")
    names = {
        (kind, int(attrs["identity"])): name
        for (kind, name), attrs in props.items()
        if kind in {"fiber", "couple", "hand"}
    }

    # Both native 2D and 3D records end with non-position fields, such as curvature.
    def table(name, columns, width, nullable=()):
        frames = _read_report(directory / name, tuple(columns), width, nullable=nullable)
        _check_times(frames, times, name)
        return frames

    fibers = table("fibers.txt", (0, 1, 2), 2 * dim + 7)
    points = table("points.txt", range(dim + 1), dim + 2)
    abscissas = (dim + 4, dim + 6)
    couples = table("couples.txt", range(dim + 7), dim + 7, abscissas)
    links = table("links.txt", range(dim + 4), dim + 5)
    scenes = []
    for fs, ps, cs, ls in zip(fibers, points, couples, links, strict=True):
        scene = Scene(fs.time)
        shapes = defaultdict(list)
        for identity, x, y, *_ in ps.rows:
            shapes[identity].append((x, y))
        for class_id, identity, length in fs.rows:
            species = names["fiber", int(class_id)]
            shape = shapes.pop(identity, [])
            if len(shape) < 2 or length <= 0:
                raise ValueError(f"Incomplete geometry for fiber {identity:g} at {fs.time:g} s")
            scene.fibers[species].append(shape)
            scene.contours[species] += length
        if shapes:
            raise ValueError(f"Unknown fiber in points.txt at {ps.time:g} s")

        partners = defaultdict(set)
        for _, fiber, hand, abscissa, *position in ls.rows:
            partners[fiber, names["hand", int(hand)], abscissa].add(tuple(position))
        for row in cs.rows:
            species = names["couple", int(row[0])]
            pos = row[3 : 3 + dim]
            fiber1, abs1, fiber2, abs2 = row[3 + dim :]
            if (fiber1 == 0) != math.isnan(abs1) or (fiber2 == 0) != math.isnan(abs2):
                raise ValueError(f"Invalid bound-hand abscissa in couples.txt at {cs.time:g} s")
            state = int(fiber1 != 0) + int(fiber2 != 0)
            scene.couples[species, state].append(pos[:2])
            if state == 2:
                scene.bridges[species] += int(fiber1 != fiber2)
                # fiber:link reports the OTHER hand position. If coincident sites admit
                # multiple partners, retain only the center measured by couple:state.
                attrs = props["couple", species]
                left = partners[fiber2, attrs["hand2"], abs2]
                right = partners[fiber1, attrs["hand1"], abs1]
                if len(left) == len(right) == 1:
                    a, b = next(iter(left)), next(iter(right))
                    if all(
                        math.isclose((s + t) / 2, u, rel_tol=1e-8, abs_tol=1e-8)
                        for s, t, u in zip(a, b, pos, strict=True)
                    ):
                        scene.spans[species].append((a[:2], b[:2]))
        scenes.append(scene)
    return scenes, props


def _counts(scene: Scene, species: Species):
    kind, name = species
    if kind == "fiber":
        return len(scene.fibers[name]), scene.contours[name], "", "", "", "", ""
    states = [len(scene.couples[name, i]) for i in range(3)]
    return sum(states), "", *states, len(scene.spans[name]), scene.bridges[name]


def _render(directory: Path, scenes: list[Scene], species: list[Species], dim: int):
    colors = {}
    for kind, palette in [("fiber", FIBER_COLORS), ("couple", COUPLE_COLORS)]:
        for i, key in enumerate(key for key in species if key[0] == kind):
            colors[key] = palette[i % len(palette)]

    figure = Figure(figsize=(8, 4.8), dpi=100, facecolor="white")
    canvas = FigureCanvasAgg(figure)
    ax = figure.add_axes((0.09, 0.14, 0.60, 0.72))
    # Keep a fixed field of view and identical physical scales along both axes.
    bounds = [math.inf, -math.inf, math.inf, -math.inf]
    for scene in scenes:
        for group in (*scene.fibers.values(), *scene.spans.values(), scene.couples.values()):
            for polyline in group:
                for x, y in polyline:
                    bounds = [
                        min(x, bounds[0]),
                        max(x, bounds[1]),
                        min(y, bounds[2]),
                        max(y, bounds[3]),
                    ]
    xmin, xmax, ymin, ymax = bounds
    cx, cy = (xmin + xmax) / 2, (ymin + ymax) / 2
    width = max(xmax - xmin, 1.35 * (ymax - ymin), 0.1) * 1.13
    ax.set(
        xlim=(cx - width / 2, cx + width / 2),
        ylim=(cy - width / 2.7, cy + width / 2.7),
        xlabel="x (µm)",
        ylabel="y (µm)",
    )
    ax.set_aspect("equal", adjustable="box")
    ax.grid(color="#e8edef", linewidth=0.65)
    ax.spines[["top", "right"]].set_visible(False)
    title = "Cytosim trajectory" + ("  ·  xy projection" if dim == 3 else "")
    figure.text(0.09, 0.94, title, fontsize=15, color="#18282e")
    clock = figure.text(0.69, 0.94, "", fontsize=12, ha="right", color="#263c43")
    lines = LineCollection([], linewidths=2, zorder=2)
    ax.add_collection(lines)
    markers = {}
    handles = []
    for kind, name in species:
        color = colors[kind, name]
        marker = "_" if kind == "fiber" else "o"
        handles.append(
            Line2D([], [], marker=marker, markersize=9, color=color, linestyle="none", label=name)
        )
        if kind == "fiber":
            (markers[kind, name, 0],) = ax.plot(
                [], [], "+", color=color, markersize=8, markeredgewidth=1.7, zorder=4
            )
        else:
            for state, symbol in enumerate(STATE_MARKERS):
                (markers[kind, name, state],) = ax.plot(
                    [],
                    [],
                    marker=symbol,
                    linestyle="none",
                    markersize=(3.5, 5, 5)[state],
                    markeredgewidth=0.85,
                    markeredgecolor=color,
                    markerfacecolor="none" if state == 0 else color,
                    alpha=(0.55, 0.91, 1)[state],
                    zorder=3 + state,
                )
    if len(handles) > 7:
        handles = handles[:7] + [
            Line2D([], [], linestyle="none", label=f"{len(handles) - 7} more in CSV")
        ]
    figure.legend(
        handles=handles,
        loc="upper left",
        bbox_to_anchor=(0.72, 0.87),
        frameon=False,
        fontsize=9,
        title="Species",
        title_fontsize=10,
        alignment="left",
    )
    key = []
    if any(kind == "fiber" for kind, _ in species):
        key.append(Line2D([], [], linestyle="none", marker="+", color="#33474f", label="Plus end"))
    if any(kind == "couple" for kind, _ in species):
        for i, label in enumerate(STATE_LABELS):
            key.append(
                Line2D(
                    [],
                    [],
                    linestyle="none",
                    color="#33474f",
                    marker=STATE_MARKERS[i],
                    markerfacecolor="none" if i == 0 else "#33474f",
                    label=label,
                )
            )
    figure.legend(
        handles=key,
        loc="lower left",
        bbox_to_anchor=(0.72, 0.09),
        frameon=False,
        fontsize=9,
        title="Symbols",
        title_fontsize=10,
        alignment="left",
    )
    images = []
    for scene in scenes:
        paths, linecolors, widths = [], [], []
        for kind, name in species:
            color = colors[kind, name]
            paths_for_species = scene.fibers[name] if kind == "fiber" else scene.spans[name]
            paths.extend(paths_for_species)
            linecolors.extend([color] * len(paths_for_species))
            widths.extend([2.25 if kind == "fiber" else 1.0] * len(paths_for_species))
            for state in range(1) if kind == "fiber" else range(3):
                coords = (
                    [shape[-1] for shape in scene.fibers[name]]
                    if kind == "fiber"
                    else scene.couples[name, state]
                )
                markers[kind, name, state].set_data(*zip(*coords) if coords else ([], []))
        lines.set_segments(paths)
        lines.set_colors(linecolors)
        lines.set_linewidths(widths)
        clock.set_text(f"{scene.time:.7g} s")
        canvas.draw()
        rgb = Image.frombytes(
            "RGBA", canvas.get_width_height(), bytes(canvas.buffer_rgba())
        ).convert("RGB")
        images.append(rgb.convert("P", palette=Image.Palette.ADAPTIVE))
    rgb.save(directory / "trajectory.png")
    images[0].save(
        directory / "trajectory.gif",
        save_all=True,
        append_images=images[1:],
        loop=0,
        duration=100,
        disposal=2,
    )


def generate_native_results(directory: Path, expected_times: list[float], dimension: int) -> dict:
    """Save actual native observations and movies of the supported object types."""
    if dimension not in {2, 3}:
        raise ValueError("The trajectory renderer expects a 2D or 3D Cytosim report.")
    scenes, props = _read_scenes(directory, expected_times, dimension)
    species = [item for item in props if item[0] in {"fiber", "couple"}]
    columns = (
        "time_s",
        "object_type",
        "species",
        "count",
        "total_contour_length_um",
        "unbound",
        "singly_bound",
        "doubly_bound",
        "resolved_head_spans",
        "bridging_distinct_fibers",
    )
    observed = set()
    peak = Counter()
    peak_bridges = Counter()
    any_spans = 0
    with (directory / "measurements.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        for scene in scenes:
            for key in species:
                counts = _counts(scene, key)
                writer.writerow((scene.time, *key, *counts))
                if counts[0]:
                    observed.add(key)
                if key[0] == "couple":
                    peak[key[1]] = max(peak[key[1]], counts[4])
                    any_spans += counts[5]
                    peak_bridges[key[1]] = max(peak_bridges[key[1]], scene.bridges[key[1]])
    artifacts = ["measurements.csv"]
    others = sorted({kind for kind, _ in props} - {"simul", "space", "fiber", "couple", "hand"})
    coverage = {
        "object_types_shown": sorted({kind for kind, _ in observed}),
        "other_defined_types": others,
        "space_boundary_shown": False,
        "view": "xy projection" if dimension == 3 else "xy plane",
        "doubly_bound_head_spans_across_frames": any_spans,
    }
    if observed:
        _render(directory, scenes, [key for key in species if key in observed], dimension)
        coverage["playback_frames_per_second"] = 10
        artifacts.extend(["trajectory.png", "trajectory.gif"])
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            # Creating MP4 is optional. Preserve the GIF and report conversion diagnostics.
            try:
                subprocess.run(
                    [
                        ffmpeg,
                        "-nostdin",
                        "-y",
                        "-v",
                        "error",
                        "-ignore_loop",
                        "1",
                        "-i",
                        "trajectory.gif",
                        "-an",
                        "-r",
                        "10",
                        "-c:v",
                        "libx264",
                        "-pix_fmt",
                        "yuv420p",
                        "-movflags",
                        "+faststart",
                        "trajectory.mp4",
                    ],
                    cwd=directory,
                    capture_output=True,
                    text=True,
                    timeout=120,
                    check=True,
                )
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
                coverage["mp4_error"] = str(exc)
                if isinstance(exc, subprocess.CalledProcessError):
                    coverage["mp4_error"] += " " + exc.stderr[-400:]
                (directory / "trajectory.mp4").unlink(missing_ok=True)
            else:
                artifacts.append("trajectory.mp4")
    else:
        coverage["message"] = "No fiber or couple coordinates were present in the recorded frames."
    return {
        "frame_count": len(scenes),
        "first_time_s": scenes[0].time,
        "last_time_s": scenes[-1].time,
        "peak_doubly_bound_by_species": dict(peak),
        "peak_bridging_distinct_fibers_by_species": dict(peak_bridges),
        "initial_bridges_by_species": {name: scenes[0].bridges[name] for name in peak_bridges},
        "final_bridges_by_species": {name: scenes[-1].bridges[name] for name in peak_bridges},
        "visualization": coverage,
        "artifacts": artifacts,
    }
