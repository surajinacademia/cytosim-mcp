"""Verify a model's live actin–myosin trial from Cytosim's resolved properties and reports."""

import argparse
import json
import math
from pathlib import Path

from PIL import Image

from cytosim_mcp.native_results import _read_scenes
from cytosim_mcp.results import _read_report


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check(directory):
    manifest = json.loads((directory / "manifest.json").read_text())
    require(manifest["state"] == "complete" and manifest["exit_code"] == 0, "Run incomplete")
    for key, value in {
        "dimension": 2,
        "duration_s": 1.5,
        "time_step_s": 0.001,
        "sample_interval_s": 0.05,
        "seed": 17,
        "viscosity_pa_s": 0.1,
        "thermal_energy_pn_um": 0.0042,
        "binding_grid_step_um": 0.1,
    }.items():
        require(manifest["model"][key] == value, f"Incorrect {key}")

    scenes, props = _read_scenes(directory, [i / 20 for i in range(31)], 2)
    first, last = scenes[0], scenes[-1]
    initial = sorted(
        (f for shapes in first.fibers.values() for f in shapes), key=lambda f: f[0][1]
    )
    require(len(initial) == 2, "Expected two filaments")
    for shape, y, sign in zip(initial, (0, 0.02), (1, -1), strict=True):
        for i, point in enumerate(shape):
            world = (sign * (2.4 * i / (len(shape) - 1) - 1.2), y)
            require(math.dist(point, world) < 1e-6, "Incorrect filament centerline or polarity")
    for name in first.fibers:
        fiber = props["fiber", name]
        require(
            fiber["activity"] == "none"
            and fiber["rigidity"] == "0.08"
            and fiber["segmentation"] == "0.2"
            and fiber["confine"].split(",")[0] == "0",
            f"Incorrect filament properties for {name}",
        )
    spans = {"move": [-0.60, -0.30, 0, 0.30, 0.60], "bind": [-0.45, 0.15, 0.45]}
    species = {}
    for (kind, name), couple in props.items():
        if kind != "couple":
            continue
        hands = [props["hand", couple[key]] for key in ("hand1", "hand2")]
        activity = hands[0]["activity"]
        require(activity in spans and activity not in species, "Unexpected couple class")
        species[activity] = name
        for head in hands:
            require(
                head["activity"] == activity
                and head["binding"] == "4, 0.04"
                and head["unbinding"] == "0.8, inf",
                f"Incorrect head kinetics for {name}",
            )
            if activity == "move":
                require(
                    head["unloaded_speed"] == "0.65" and head["stall_force"] == "3",
                    "Incorrect motor speed or stall force",
                )
        require(
            couple["stiffness"] == "15"
            and couple["diffusion"] == "0.5"
            and couple["length"] == "0",
            f"Incorrect complex properties for {name}",
        )
        actual = sorted(first.spans[name], key=lambda pair: pair[0][0])
        require(len(actual) == len(spans[activity]), f"Incorrect initial bridges for {name}")
        for (left, right), x in zip(actual, spans[activity], strict=True):
            a, b = sorted((left, right), key=lambda p: p[1])
            require(
                math.dist(a, (x, 0)) < 1e-6 and math.dist(b, (x, 0.02)) < 1e-6,
                f"Incorrect initial attachment sites for {name}",
            )
        for scene in scenes:
            count = sum(len(scene.couples[name, state]) for state in range(3))
            require(count == len(actual), f"Incorrect molecule count for {name} at {scene.time}")
    require(species.keys() == spans.keys(), "Missing motors or linkers")
    fibers = _read_report(directory / "fibers.txt", (1, 2, 3, 4), 11)
    for frame in fibers:
        require(
            len(frame.rows) == 2 and all(abs(r[1] - 2.4) < 1e-5 for r in frame.rows),
            "Filament count or contour length changed",
        )
    _, _, x1, y1 = fibers[-1].rows[0]
    _, _, x2, y2 = fibers[-1].rows[1]
    with Image.open(directory / "trajectory.gif") as gif:
        require(gif.format == "GIF" and gif.n_frames == len(scenes), "Incomplete movie")
        for i in range(gif.n_frames):
            gif.seek(i)
            gif.load()
    return {
        "run_id": manifest["run_id"],
        "frames": len(scenes),
        "motor_bridges_initial": first.bridges[species["move"]],
        "motor_bridges_final": last.bridges[species["move"]],
        "linker_bridges_final": last.bridges[species["bind"]],
        "center_separation_final_um": math.hypot(x2 - x1, y2 - y1),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_directory", type=Path)
    print(json.dumps(check(parser.parse_args().run_directory), indent=2))
