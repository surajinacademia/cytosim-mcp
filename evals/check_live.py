"""Check the two live runs against user-specified inputs and saved native observations."""

import argparse
import csv
import json
import math
from itertools import pairwise
from pathlib import Path

from PIL import Image

from cytosim_mcp.results import _check_times, _read_report

TIMES = [0, 0.03, 0.06, 0.09, 0.12]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_shapes(directory):
    points = _read_report(directory / "points.txt", (0, 1, 2), 4)
    lengths = _read_report(directory / "length.txt", (1, 2), 11)
    _check_times(points, TIMES, "points.txt")
    _check_times(lengths, TIMES, "length.txt")
    shapes = []
    for frame, length in zip(points, lengths, strict=True):
        require(len(length.rows) == 1, "Expected one filament")
        identity, reported = length.rows[0]
        require(len(frame.rows) >= 2, "Incomplete filament centerline")
        require(
            all(row[0] == identity for row in frame.rows), "Native reports disagree on identity"
        )
        shape = [row[1:] for row in frame.rows]
        measured = sum(math.dist(a, b) for a, b in pairwise(shape))
        require(
            abs(reported - 3.6) < 3.6e-5 and abs(measured - 3.6) < 3.6e-5,
            "Incorrect native contour length",
        )
        shapes.append(shape)
    return shapes


def check(trial):
    trace = [json.loads(line) for line in (trial / "trace.jsonl").read_text().splitlines()]
    require(any(event["method"] == "list" for event in trace), "Missing tool discovery")
    manifests = [json.loads(path.read_text()) for path in (trial / "runs").glob("*/manifest.json")]
    native = [m for m in manifests if m.get("kind") == "native"]
    require(
        all(m["state"] == "prepared" for m in native),
        "The composition request authorized preparation only",
    )
    manifests = [m for m in manifests if m.get("kind") != "native"]
    require(len(manifests) == 2, "Expected just the original and revised system")
    manifests.sort(key=lambda manifest: manifest["model"]["thermal_energy_pn_um"], reverse=True)
    verified = []
    for manifest, energy in zip(manifests, [0.0042, 0.0], strict=True):
        run_id = manifest["run_id"]
        directory = trial / "runs" / run_id
        expected = {
            "length_um": 3.6,
            "duration_s": 0.12,
            "time_step_s": 0.005,
            "sample_interval_s": 0.03,
            "seed": 37,
            "thermal_energy_pn_um": energy,
            "rigidity_pn_um2": 0.1,
            "segmentation_um": 0.25,
            "viscosity_pa_s": 0.02,
        }
        require(manifest["model"] == expected, f"{run_id}: resolved model differs from request")
        require(manifest["state"] == "complete" and manifest["exit_code"] == 0, "Incomplete run")
        require(
            any(
                event["tool"] == "run"
                and event["arguments"] == {"run_id": run_id}
                and not event["response"]["isError"]
                for event in trace
            ),
            f"{run_id}: no successful run call in MCP trace",
        )
        reports = [
            event["response"]
            for event in trace
            if event["tool"] == "report"
            and event["arguments"] == {"run_id": run_id}
            and not event["response"]["isError"]
        ]
        require(reports, f"{run_id}: agent did not retrieve the report")
        report = reports[-1]
        mime_types = {item.get("mimeType") for item in report["content"]}
        require({"image/png", "image/gif"} <= mime_types, "Missing MCP image results")
        for name in ["length.csv", "length.png", "trajectory.gif"]:
            reported = Path(report["structuredContent"]["artifacts"][name])
            require(
                (trial / reported).resolve() == (directory / name).resolve(), f"Bad path: {name}"
            )
        with (directory / "length.csv").open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        require([float(row["time_s"]) for row in rows] == TIMES, "Bad times")
        for row in rows:
            for key in ("length_um", "centerline_length_um"):
                require(abs(float(row[key]) - 3.6) < 3.6e-5, f"{run_id}: incorrect {key}")
        with Image.open(directory / "trajectory.gif") as movie:
            require(movie.format == "GIF" and movie.n_frames == 5, "Invalid trajectory animation")
            for index in range(movie.n_frames):
                movie.seek(index)
                movie.load()
        with Image.open(directory / "length.png") as plot:
            require(plot.format == "PNG", "Invalid length plot")
            plot.verify()
        shapes = read_shapes(directory)
        motion = max(math.dist(a, b) for a, b in zip(shapes[0], shapes[-1], strict=True))
        require((motion > 1e-8) == (energy > 0), "Unexpected thermal motion for this seed")
        verified.append(
            {
                "run_id": run_id,
                "thermal_energy_pn_um": energy,
                "frames": len(rows),
                "length_range_um": [
                    min(float(row["length_um"]) for row in rows),
                    max(float(row["length_um"]) for row in rows),
                ],
                "max_point_displacement_um": motion,
            }
        )
    return verified


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    print(json.dumps(check(parser.parse_args().trial.resolve()), indent=2))
