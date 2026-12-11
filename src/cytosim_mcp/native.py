"""Prepare and execute literal Cytosim object declarations with managed native outputs."""

import fcntl
import hashlib
import math
import os
import re
import resource
import subprocess
import sys
from datetime import UTC, datetime
from decimal import Decimal
from functools import cached_property
from importlib.metadata import distribution
from pathlib import Path
from typing import Literal, Self
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .workflow import _engine, _manifest, _render_lock, _save

# This is the set/new subset accepted for execution. Discovery also covers engine
# features outside this subset, including constructs that can read files or run scripts.
PROPERTY_FIELDS = {
    "space": "shape dimensions",
    "fiber": (
        "activity rigidity segmentation min_length max_length total_polymer persistent "
        "viscosity drag_radius drag_length drag_model binding_key confine confine2 steric "
        "growing_speed growing_off_speed growing_force shrinking_speed shrinking_force "
        "catastrophe_rate catastrophe_rate_stalled rescue_rate rebirth_rate hydrolysis_rate "
        "unhydrolyzed_prob fate stall_outside shrink_outside catastrophe_outside max_chewing_speed"
    ),
    "hand": (
        "activity binding unbinding binding_key binding_range binding_rate unbinding_rate "
        "unbinding_force bind_also_end bind_only_end bind_only_growing_end bind_only_free_end "
        "hold_growing_end hold_shrinking_end stall_force unloaded_speed limit_speed diffusion "
        "step_size stepping_stride stepping_force forward_rate backward_rate specificity "
        "footprint track_end stiffness mobility rescue_prob cutting_rate chewing_speed "
        "nucleate nucleation_limit nucleate_in_plane branch_angle nucleation_angle"
    ),
    "couple": (
        "activity hand1 hand2 stiffness length diffusion fast_diffusion min_loop "
        "trans_activated specificity confine torque rest_angle angular_stiffness "
        "activation deactivation flip save_unbound"
    ),
    "single": "activity hand stiffness length diffusion fast_diffusion save_unbound speed confine",
    "bead": "viscosity steric confine drag",
    "solid": "viscosity steric confine drag",
    "sphere": "viscosity steric confine point_mobility piston_effect",
}
CREATE_FIELDS = {
    "space": "radius diameter length width height edge curvature bottom top thickness",
    "fiber": "length reference plus_end minus_end end_state",
    "couple": "attach1 attach2",
    "single": "attach",
    "solid": "point1 point2 point3 point4 point5 point6 point7 point8",
    "sphere": "radius",
    "bead": "radius",
}
PLACEMENT = "position direction orientation rotation placement translation mark"
SHAPES = {
    "square",
    "rectangle",
    "cube",
    "sphere",
    "circle",
    "capsule",
    "spherocylinder",
    "banana",
    "torus",
    "dice",
    "strip",
    "semi_periodic",
    "periodic",
    "ellipse",
    "cylinder",
    "cylinderP",
    "cylinderZ",
    "bicylinder",
    "disc",
    "ring",
}
# SpaceProp::newSpace selects the 3D constructors; SpaceRing checks DIM in its constructor.
THREE_D_ONLY = {"disc", "cylinderZ", "bicylinder", "ring"}


def _shapes(dimension: int) -> set[str]:
    if dimension not in (2, 3):
        raise ValueError("Choose dimension 2 or 3.")
    return SHAPES - THREE_D_ONLY if dimension == 2 else SHAPES


TOKEN = r"[A-Za-z][A-Za-z0-9_]{0,63}"
NUMBER = r"[+-]?(?:(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)"
COMMAND = re.compile(
    rf"(?:set\s+(?P<kind>{TOKEN})\s+(?P<name>{TOKEN})"
    rf"|new\s+(?:(?P<count>[0-9]{{1,5}})\s+)?(?P<object>{TOKEN})(?:[ \t]+(?P<qual>{TOKEN}))?)"
    r"\s*(?:\{(?P<body>[^{}]*)\})?\s*;?\s*",
    re.ASCII,
)
REPORTS = {
    "fibers.txt": "fiber",
    "points.txt": "fiber:points",
    "couples.txt": "couple:state",
    "links.txt": "fiber:link",
}
NATIVE_FILES = (
    "config.cym",
    "properties.cmp",
    "objects.cmo",
    "messages.cmo",
    *REPORTS,
    "stdout.log",
    "stderr.log",
    "manifest.json",
)


def execution_surface(dimension: int = 2) -> dict:
    """Describe the native declaration grammar the MCP accepts for execution."""
    return {
        "set": {k: v.split() for k, v in PROPERTY_FIELDS.items()},
        "new": {k: (v + " " + PLACEMENT).split() for k, v in CREATE_FIELDS.items()},
        "dimension": dimension,
        "input_schema": NativeSpec.model_json_schema(),
        "example_arguments": example_arguments(dimension),
        "space_shapes": sorted(_shapes(dimension)),
        "syntax": "set CATEGORY NAME { key = value; ... } and new [COUNT] NAME { ... }. "
        "Define a space and create it before creating other objects. Use literal numbers "
        "and identifiers. Write coordinate vector components separated by spaces and distinct "
        "property values separated by commas. Use separate new statements for distinct positions. "
        "Time, unit-bearing simulation options, seed, running, and reports are managed by prepare_native.",
        "limits": {
            "initial_objects": 2048,
            "estimated_fiber_points": 32_768,
            "integration_steps": 50000,
            "saved_frames": 201,
            "wall_time_s": 120,
            "file_size_mib": 32,
            "binding_grid_cells_estimate": 2_000_000,
        },
    }


def example_arguments(dimension: int) -> dict:
    """A minimal valid call that clients can use to learn the native tool's input shape."""
    return {
        "spec": {
            "declarations": "set space cell { shape = sphere }\nnew cell { radius = 2 }\n"
            "set fiber filament { rigidity = 0.08; segmentation = 0.2 }\n"
            "new filament { length = 1 }",
            "dimension": dimension,
            "duration_s": 0.01,
            "time_step_s": 0.001,
            "sample_interval_s": 0.005,
            "seed": 1,
        }
    }


def _tokens(key: str, value: str) -> list[str]:
    tokens = re.split(r"[,\s]+", value)
    if not 1 <= len(tokens) <= 24 or not all(tokens):
        raise ValueError(f"Expected a literal value for {key}.")
    for token in tokens:
        if token.lower().lstrip("+-") in {"inf", "infinity", "nan"}:
            if key in {
                "unbinding",
                "unbinding_force",
                "total_polymer",
                "max_length",
            } and token in {"inf", "+inf"}:
                continue
            raise ValueError(f"Nonfinite value for {key}.")
        if re.fullmatch(TOKEN, token) or re.fullmatch(r"(?:first|last)-[0-9]{1,4}", token):
            continue
        if not re.fullmatch(NUMBER, token) or abs(float(token)) > 1e6:
            raise ValueError(
                f"Unsupported value in {key}: {token!r}. Use literal numbers or names."
            )
    return tokens


def _declarations(source: str, dimension: int, grid_step: float, duration: float) -> str:
    # Reconstruct only explicitly parsed statements. Comments, delimiters and other native
    # commands can never become executable through application-controlled report generation.
    source = re.sub(r"%[^\n]*", "", source).strip()
    species: dict[str, str] = {}
    output = []
    object_count = fiber_points = 0
    fiber_properties = {}
    have_space = False
    offset = 0
    while offset < len(source):
        m = COMMAND.match(source, offset)
        if not m:
            raise ValueError(
                f"Expected a literal set/new declaration at {source[offset : offset + 55]!r}."
            )
        kind = m["kind"]
        setting = kind is not None
        if setting:
            name = m["name"]
            if kind not in PROPERTY_FIELDS:
                raise ValueError(
                    f"Unsupported declaration category {kind!r}. See discover(category='execution')."
                )
            if name in species or name in PROPERTY_FIELDS or name in {"system", "simul"}:
                raise ValueError(f"Use a unique species name instead of {name!r}.")
            species[name] = kind
            allowed = set(PROPERTY_FIELDS[kind].split())
            header = f"set {kind} {name}"
        else:
            name = m["qual"] or m["object"]
            kind = species.get(name)
            if kind not in CREATE_FIELDS or (m["qual"] and m["object"] != kind):
                raise ValueError(f"Cannot create {name!r}. Define its species before new.")
            count = int(m["count"] or 1)
            object_count += count
            if count < 1 or object_count > 2048:
                raise ValueError("Supply positive object counts totaling at most 2048.")
            if kind != "space" and not have_space:
                raise ValueError("Create a reference space before other objects.")
            have_space |= kind == "space"
            allowed = set((CREATE_FIELDS[kind] + " " + PLACEMENT).split())
            header = f"new {count} {name}"
        params = {}
        for line in re.split(r"[;\n]", m["body"] or ""):
            if not line.strip():
                continue
            key, sep, value = line.strip().partition("=")
            key, value = key.strip(), value.strip()
            if not sep or key not in allowed or key in params:
                raise ValueError(
                    f"Unsupported or duplicate {header} option {key!r}. Allowed: {', '.join(sorted(allowed))}"
                )
            tokens = _tokens(key, value)
            if key == "shape" and dimension == 2 and value == "disc":
                raise ValueError("Use shape=circle or shape=sphere for a 2D disk. disc is 3D.")
            if key == "shape" and value not in _shapes(dimension):
                raise ValueError(f"Unsupported literal space shape {value!r}.")
            if key == "segmentation" and not 0.01 <= float(value) <= 100:
                raise ValueError("Use segmentation from 0.01 to 100 µm.")
            if kind == "space" and key not in {"shape", *PLACEMENT.split()}:
                sizes = [float(t) for t in tokens]
                span = 2 * max(abs(v) for v in sizes)
                if not math.isfinite(span) or (4 + span / grid_step) ** dimension > 2_000_000:
                    raise ValueError(
                        "Space size and binding_grid_step_um exceed the local grid budget."
                    )
            if (
                kind == "fiber"
                and key == "length"
                and any(not 0 < float(t) <= 100 for t in tokens)
            ):
                raise ValueError("Use positive initial filament lengths up to 100 µm.")
            if kind == "solid" and key.startswith("point"):
                # The native extended form can multiply points and attach additional objects.
                fields = [part.strip() for part in value.split(",")]
                if (
                    len(fields) != 2
                    or re.fullmatch(r"[0-9]+", fields[0])
                    or not re.fullmatch(NUMBER, fields[1])
                ):
                    raise ValueError("Specify one solid point per option as position, radius.")
            params[key] = value
        if kind == "fiber":
            if setting:
                fiber_properties[name] = params
            else:
                prop = fiber_properties[name]
                # Bound total discretization including growth over the requested run.
                length = sum(float(t) for t in _tokens("length", params.get("length", "1")))
                length = max(length, float(prop.get("min_length", "0")))
                for speed_key in ("growing_speed", "growing_off_speed", "shrinking_speed"):
                    length += duration * sum(
                        abs(float(t)) for t in _tokens(speed_key, prop.get(speed_key, "0"))
                    )
                fiber_points += count * (
                    2 + math.ceil(length / float(prop.get("segmentation", "1")))
                )
                if fiber_points > 32768:
                    raise ValueError(
                        "Initial fiber count, growth, duration and segmentation exceed the local fiber-point budget."
                    )
        if setting and kind == "space" and "shape" not in params:
            raise ValueError("Each space definition needs a supported shape.")
        block = "\n".join(f"    {k} = {v};" for k, v in params.items())
        output.append(f"{header} {{\n{block}\n}}" if params or setting else header)
        offset = m.end()
    if not have_space:
        raise ValueError("Supply at least a space definition and a new statement creating it.")
    return "\n".join(output)


class NativeSpec(BaseModel):
    """A native model in µm, pN and seconds. Define and create its space in declarations."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, allow_inf_nan=False)
    declarations: str = Field(
        min_length=1,
        max_length=48_000,
        description=(
            "Native literal set/new statements defining space, fiber, hand, couple or other supported "
            "object species and their instances. Create the reference space first. Use discovery "
            "for valid parameter names. Omit set simul, run, reports and file operations."
        ),
    )
    dimension: Literal[2, 3] = 2
    duration_s: float = Field(1, ge=0.0001, le=60, description="Total simulated time in seconds.")
    time_step_s: float = Field(0.001, ge=0.0001, le=0.1)
    sample_interval_s: float = Field(0.05, ge=0.0001, le=60)
    seed: int = Field(1, ge=1, le=2**32 - 1)
    viscosity_pa_s: float = Field(0.1, gt=0, le=1e3)
    thermal_energy_pn_um: float = Field(0.0042, ge=0, le=1)
    binding_grid_step_um: float = Field(0.1, ge=0.01, le=100)

    @model_validator(mode="after")
    def validate_native(self) -> Self:
        step, duration, interval = map(
            Decimal, map(str, (self.time_step_s, self.duration_s, self.sample_interval_s))
        )
        if duration % interval or interval % step:
            raise ValueError(
                "Pick a sample interval divisible by the time step and a duration divisible by the sample interval."
            )
        if duration / step > 50000 or duration / interval > 200:
            raise ValueError("Limit each run to 50000 integration steps and 201 saved frames.")
        if not self.native_declarations:
            raise ValueError("Supply at least one native declaration.")
        return self

    @cached_property
    def native_declarations(self) -> str:
        return _declarations(
            self.declarations, self.dimension, self.binding_grid_step_um, self.duration_s
        )


def native_config(spec: NativeSpec) -> str:
    reports = "\n".join(
        f"report {selector} {name} {{ precision=10 }}" for name, selector in REPORTS.items()
    )
    return f"""% Cytosim units: micrometers, seconds, piconewtons.
set simul system {{
    dimension = {spec.dimension}
    time_step = {spec.time_step_s}
    viscosity = {spec.viscosity_pa_s}
    kT = {spec.thermal_energy_pn_um}
    tolerance = {0.05 if spec.thermal_energy_pn_um else 1e-5}
    random_seed = {spec.seed}
    binding_grid_step = {spec.binding_grid_step_um}
}}
{spec.native_declarations}
export objects objects.cmo {{ append=0 }}
{reports}
repeat {round(spec.duration_s / spec.sample_interval_s)} {{
    run {round(spec.sample_interval_s / spec.time_step_s)} system {{ nb_frames=1; prune=0 }}
    {reports}
}}
"""


def prepare_native(root: Path, spec: NativeSpec) -> dict:
    config = native_config(spec)
    directory = root / uuid4().hex
    directory.mkdir(parents=True, mode=0o700)
    (directory / "config.cym").write_bytes(config.encode())
    manifest = {
        "kind": "native",
        "run_id": directory.name,
        "state": "prepared",
        "created_utc": datetime.now(UTC).isoformat(),
        "model": spec.model_dump(),
        "config_sha256": hashlib.sha256(config.encode()).hexdigest(),
    }
    _save(directory, manifest)
    return {**manifest, "directory": str(directory), "config": config}


def _binary(dimension: int) -> tuple[Path, str]:
    exe, version = _engine()
    if dimension == 3:
        exe = Path(distribution("cytosim").locate_file("pycytosim/wrapped_sim3D"))
        if not exe.is_file():
            raise RuntimeError("The installed Cytosim package has no native 3D executable.")
    return exe, version


def _child(dimension: int, seed: int) -> None:
    # Set limits in a dedicated process; running preexec_fn in a threaded MCP server is unsafe.
    limits = [
        (resource.RLIMIT_CPU, 120),
        (resource.RLIMIT_FSIZE, 32 << 20),
        (resource.RLIMIT_CORE, 0),
    ]
    if sys.platform.startswith("linux"):
        limits.append((resource.RLIMIT_AS, 2 << 30))
    for kind, maximum in limits:
        soft, hard = resource.getrlimit(kind)
        cap = min([maximum, *(v for v in (soft, hard) if v != resource.RLIM_INFINITY)])
        resource.setrlimit(kind, (cap, cap))
    exe, _ = _binary(dimension)
    os.execv(exe, [str(exe), f"random_seed={seed}", "config.cym"])


def _diagnostic(directory: Path) -> str:
    for name in ("stderr.log", "stdout.log", "messages.cmo"):
        path = directory / name
        if path.is_file():
            with path.open(errors="replace") as stream:
                for line in stream:
                    # Include surrounding source, since the engine often puts the ignored key
                    # or offending input line after the diagnostic.
                    if re.search(
                        r"\b(?:warn(?:ing)?|error|ignored|unused|no convergence)\b",
                        line,
                        re.IGNORECASE,
                    ):
                        context = [line, *(stream.readline() for _ in range(5))]
                        return f"{name}: {''.join(context).strip()[:1100]}"
    return ""


def execute_native(directory: Path) -> dict:
    """Execute a prepared native model once, persisting validation failures and artifacts."""
    with (directory / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return _manifest(directory)
        state = _manifest(directory)
        if state.get("kind") != "native":
            raise ValueError("Expected a native model run ID.")
        if state["state"] == "running":
            state.update(state="failed", error="Run interrupted. Prepare a new run to retry.")
            _save(directory, state)
        if state["state"] != "prepared":
            return state
        state.update(state="running", started_utc=datetime.now(UTC).isoformat())
        _save(directory, state)
        try:
            spec = NativeSpec.model_validate(state["model"])
            config = native_config(spec).encode()
            if (directory / "config.cym").is_symlink() or (
                directory / "config.cym"
            ).read_bytes() != config:
                raise ValueError("Prepared configuration changed. Prepare a new run.")
            if any(
                p.name not in {"config.cym", "manifest.json", ".lock"} for p in directory.iterdir()
            ):
                raise ValueError(
                    "Prepared directory contains unexpected files. Prepare a new run."
                )
            exe, version = _binary(spec.dimension)
            info = subprocess.run(
                [exe, "info"],
                cwd=directory,
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            state["engine"] = {
                "name": "Cytosim",
                "package_version": version,
                "build": (info.stdout + info.stderr).strip(),
                "binary_sha256": hashlib.sha256(exe.read_bytes()).hexdigest(),
                "command": [exe.name, f"random_seed={spec.seed}", "config.cym"],
            }
            _save(directory, state)
            with (
                (directory / "stdout.log").open("xb") as out,
                (directory / "stderr.log").open("xb") as err,
            ):
                result = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "cytosim_mcp.native",
                        str(spec.dimension),
                        str(spec.seed),
                    ],
                    cwd=directory,
                    stdout=out,
                    stderr=err,
                    timeout=120,
                    check=False,
                )
            state["exit_code"] = result.returncode
            diagnostic = _diagnostic(directory)
            if result.returncode:
                raise RuntimeError(
                    f"Cytosim exited with code {result.returncode}. {diagnostic or 'See stderr.log.'}"
                )
            if diagnostic:
                raise ValueError(f"Cytosim reported a problem. {diagnostic}")
            for name in (*REPORTS, "objects.cmo", "properties.cmp", "messages.cmo"):
                if not (directory / name).stat().st_size:
                    raise ValueError(f"Empty native output {name}.")
            times = [
                i * spec.sample_interval_s
                for i in range(1 + round(spec.duration_s / spec.sample_interval_s))
            ]
            with _render_lock:
                from .native_results import generate_native_results

                metrics = generate_native_results(directory, times, spec.dimension)
            state.update(
                state="complete",
                measurements=metrics,
                artifacts=[*NATIVE_FILES, *metrics["artifacts"]],
            )
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            state.update(state="failed", error=str(exc))
        state["finished_utc"] = datetime.now(UTC).isoformat()
        _save(directory, state)
        return state


if __name__ == "__main__":
    _child(int(sys.argv[1]), int(sys.argv[2]))
