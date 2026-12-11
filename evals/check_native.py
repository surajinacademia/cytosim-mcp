"""Run two bounded agent submissions and score the simulation state Cytosim produced."""

import argparse
import hashlib
import json
import math
import re
import subprocess
from collections import Counter, defaultdict
from importlib.metadata import distribution
from pathlib import Path

PREAMBLE = """set simul system {
    dimension=2; time_step=0.001; kT=0.0042; random_seed=17;
    viscosity=0.1; binding_grid_step=0.1;
}
set space cell { shape=sphere; }
new cell { radius=3; }
"""
REPORTS = """report fiber fibers.txt { precision=9; }
report fiber:points points.txt { precision=9; }
report couple:state couples.txt { precision=9; }
"""
TYPES = {"actin": "fiber", "walk": "hand", "grip": "hand", "link": "couple", "motor": "couple"}
FIELDS = {
    "fiber": {"rigidity", "segmentation", "activity", "confine"},
    "hand": {
        "activity",
        "binding",
        "binding_rate",
        "binding_range",
        "unbinding",
        "unbinding_rate",
        "unbinding_force",
        "stall_force",
        "unloaded_speed",
    },
    "couple": {"activity", "hand1", "hand2", "hands", "diffusion", "stiffness", "length"},
    "new": {"length", "position", "direction", "orientation", "reference"},
}
WORDS = {
    "none",
    "bind",
    "move",
    "diffuse",
    "off",
    "grip",
    "walk",
    "center",
    "origin",
    "plus_end",
    "minus_end",
    "centered",
    "x",
    "y",
}
NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
COMMAND = re.compile(
    r"(?:set\s+(?P<kind>fiber|hand|couple)\s+(?P<name>\w+)"
    r"|new\s+(?:(?P<count>\d{1,2})\s+)?(?:(?:fiber|couple)\s+)?(?P<target>actin|link|motor))"
    r"\b\s*(?:\{(?P<body>[^{}]*)\})?\s*;?\s*"
)
PROPERTY = re.compile(r"(?m)^set\s+(\w+)\s+(\w+)\s*\{([^{}]*)\}")


def check_fragment(source: str) -> str:
    """Return the exact literal set/new input checked for native execution."""
    if len(source.encode()) > 8192:
        raise ValueError("Fragment exceeds the 8 KiB limit.")
    code = re.sub(r"%[^\n]*", "", source).strip()
    offset = 0
    objects = 0
    definitions = set()
    while offset < len(code):
        match = COMMAND.match(code, offset)
        if match is None:
            raise ValueError(
                f"Outside the supported fragment grammar at {code[offset : offset + 40]!r}"
            )
        kind = match["kind"] or "new"
        if kind == "new":
            objects += int(match["count"] or "1")
            if objects > 20:
                raise ValueError("Fragment exceeds 20 objects.")
        else:
            name = match["name"]
            if TYPES.get(name) != kind or name in definitions:
                raise ValueError(f"Unexpected or duplicate definition: {kind} {name}")
            definitions.add(name)
        for assignment in re.split(r"[;\n]+", match["body"] or ""):
            if not assignment.strip():
                continue
            key, equals, value = assignment.partition("=")
            key, value = key.strip(), value.strip()
            if not equals or key not in FIELDS[kind]:
                # Harmless numeric aliases can be left to this engine's own parser.
                # Only allow kinetic/physical parameter names covered by the task.
                alias = re.fullmatch(
                    r"(?:binding|unbinding|attachment|detachment|stall|unloaded|motor)_"
                    r"(?:speed|velocity|rate|force|range|radius|distance)",
                    key,
                )
                if not equals or kind != "hand" or alias is None:
                    raise ValueError(f"Unsupported assignment: {assignment}")
            if value.startswith("(") and value.endswith(")"):
                value = value[1:-1].strip()
            tokens = re.split(r"[,\s]+", value)
            if not (1 <= len(tokens) <= 4):
                raise ValueError(f"Unexpected parameter arity: {assignment}")
            for token in tokens:
                if token in WORDS or (token in {"inf", "+inf"} and key == "unbinding"):
                    continue
                if token in {"inf", "+inf"} and key in {"unbinding_force", "detachment_force"}:
                    continue
                if not re.fullmatch(NUMBER, token) or abs(float(token)) > 1000:
                    raise ValueError(f"Nonliteral or out-of-range value: {assignment}")
            if key == "segmentation" and not 0.025 <= float(value) <= 5:
                raise ValueError("Segmentation outside the bounded test range.")
            if key == "length" and not 0 <= float(value) <= 5:
                raise ValueError("Length outside the bounded test range.")
        offset = match.end()
    return code


def read_frames(path: Path) -> list[list[list[str]]]:
    frames, times = [], []
    current = None
    for line in path.read_text().splitlines():
        if line.startswith("% time "):
            if current is not None:
                raise ValueError(f"{path.name}: truncated frame")
            times.append(float(line.split()[2]))
            current = []
        elif line.startswith("% end"):
            if current is None:
                raise ValueError(f"{path.name}: end outside frame")
            frames.append(current)
            current = None
        elif line.strip() and not line.lstrip().startswith("%"):
            if current is None:
                raise ValueError(f"{path.name}: data outside frame")
            current.append(line.split())
    if current is not None or times != [0, 0.002] or len(frames) != 2:
        raise ValueError(f"{path.name}: expected complete measurements at 0 and 0.002 s")
    return frames


def inspect_native(out: Path, speed: float) -> tuple[dict, tuple]:
    props = {}
    for kind, name, body in PROPERTY.findall((out / "properties.cmp").read_text()):
        props[kind, name] = {
            key.strip(): value.strip()
            for key, value in (
                entry.split("=", 1) for entry in body.strip().split(";") if entry.strip()
            )
        }
    targets = {
        ("fiber", "actin"): {
            "activity": "none",
            "rigidity": "0.08",
            "segmentation": "0.2",
            "confine": "0, 0, 0, first",
        },
        ("hand", "grip"): {"activity": "bind", "binding": "4, 0.04", "unbinding": "0.8, inf"},
        ("hand", "walk"): {
            "activity": "move",
            "binding": "4, 0.04",
            "unbinding": "0.8, inf",
            "stall_force": "3",
            "unloaded_speed": str(speed),
        },
        ("couple", "link"): {
            "activity": "diffuse",
            "length": "0",
            "hand1": "grip",
            "hand2": "grip",
            "stiffness": "15",
            "diffusion": "0.5",
        },
        ("couple", "motor"): {
            "activity": "diffuse",
            "length": "0",
            "hand1": "walk",
            "hand2": "walk",
            "stiffness": "15",
            "diffusion": "0.5",
        },
    }
    for obj, params in targets.items():
        for key, expected in params.items():
            found = props.get(obj, {}).get(key)
            if found != expected:
                raise ValueError(f"{obj[1]}.{key}: native value {found!r}, expected {expected!r}")
    fibers = read_frames(out / "fibers.txt")
    points = read_frames(out / "points.txt")
    couples = read_frames(out / "couples.txt")
    members = {int(props["couple", n]["identity"]): n for n in ("link", "motor")}
    actin_class = int(props["fiber", "actin"]["identity"])
    for i, (fs, ps, cs) in enumerate(zip(fibers, points, couples, strict=True)):
        fids = {int(r[1]) for r in fs}
        if (
            len(fs) != 2
            or len(fids) != 2
            or not all(
                int(r[0]) == actin_class and math.isclose(float(r[2]), 2.4, abs_tol=1e-7)
                for r in fs
            )
        ):
            raise ValueError(f"Frame {i}: expected exactly two 2.4 µm actin filaments")
        shapes = defaultdict(list)
        for r in ps:
            shapes[int(r[0])].append((float(r[1]), float(r[2])))
        if set(shapes) != fids or not all(
            len(shape) > 1 and all(math.isfinite(value) for p in shape for value in p)
            for shape in shapes.values()
        ):
            raise ValueError(f"Frame {i}: invalid centerlines")
        counts = Counter(members[int(r[0])] for r in cs)
        if counts != {"link": 3, "motor": 5}:
            raise ValueError(f"Frame {i}: native object counts {dict(counts)}")
        if i == 0:
            # Indices within a fiber follow its minus-to-plus direction.
            ordered = sorted((tuple(shape) for shape in shapes.values()), key=lambda s: s[0][1])
            for shape, y, sign in zip(ordered, (0, 0.02), (1, -1), strict=True):
                expected_x = [
                    -1.2 * sign + 2.4 * sign * j / (len(shape) - 1) for j in range(len(shape))
                ]
                if any(
                    abs(py - y) > 1e-7 or abs(px - x) > 1e-7
                    for (px, py), x in zip(shape, expected_x, strict=True)
                ):
                    raise ValueError(
                        "Incorrect initial filament position, straightness or polarity"
                    )
            initial = (ordered, sorted((members[int(r[0])], *r[2:]) for r in cs))
    # Class IDs reflect declaration order. Compare class names and effective native parameters.
    for params in props.values():
        params.pop("identity", None)
    props["hand", "walk"].pop("unloaded_speed")
    return {
        "saved_times_s": [0, 0.002],
        "fiber_count": 2,
        "couple_counts": dict(counts),
        "unloaded_speed_um_s": speed,
    }, (props, initial)


def execute_native(engine: Path, fragment: str, out: Path) -> None:
    config = (
        PREAMBLE + fragment + "\n" + REPORTS + "run 2 system { nb_frames=1; prune=0; }\n" + REPORTS
    )
    (out / "config.cym").write_text(config)
    with (out / "stdout.log").open("w") as stdout, (out / "stderr.log").open("w") as stderr:
        process = subprocess.run(
            [engine, "random_seed=17", "config.cym"],
            cwd=out,
            stdout=stdout,
            stderr=stderr,
            timeout=15,
            check=False,
        )
    if process.returncode:
        raise ValueError(
            f"Native process returned {process.returncode}; see {out.name}/stderr.log"
        )
    messages = [out / "stdout.log", out / "stderr.log", out / "messages.cmo"]
    for path in messages:
        for line in path.read_text().splitlines():
            if re.search(
                r"\b(?:warn(?:ing)?|error|ignored|unused|no convergence)\b", line, re.IGNORECASE
            ):
                raise ValueError(f"Native diagnostic in {path.name}: {line.strip()}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    trial = parser.parse_args().trial.resolve()
    package = distribution("cytosim")
    if package.version != "1.0.5":
        raise RuntimeError("This native test targets the 2D Cytosim 1.0.5 conda package.")
    engine = Path(package.locate_file("pycytosim/wrapped_sim2D"))
    out = trial / "verification"
    out.mkdir()
    result = {
        "cytosim": package.version,
        "binary_sha256": hashlib.sha256(engine.read_bytes()).hexdigest(),
        "cases": {},
    }
    comparisons = {}
    for label, speed in (("base", 0.65), ("edited", -0.65)):
        stage = "submission"
        try:
            case = out / label
            case.mkdir()
            fragment = (trial / (label + ".cym")).read_text()
            stage = "fragment_restriction"
            fragment = check_fragment(fragment)
            stage = "native_execution"
            execute_native(engine, fragment, case)
            stage = "physical_state"
            measured, comparisons[label] = inspect_native(case, speed)
            result["cases"][label] = {"passed": True, **measured}
        except (ValueError, KeyError, IndexError, OSError, subprocess.TimeoutExpired) as error:
            result["cases"][label] = {"passed": False, "stage": stage, "error": str(error)}
    result["only_motor_direction_changed"] = (
        comparisons["base"] == comparisons["edited"] if len(comparisons) == 2 else None
    )
    result["passed"] = result["only_motor_direction_changed"] is True
    summary = json.dumps(result, indent=2) + "\n"
    (out / "result.json").write_text(summary)
    print(summary, end="")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
