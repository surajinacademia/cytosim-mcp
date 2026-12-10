"""Prepare and execute independent local runs of the supported Cytosim model."""

import fcntl
import hashlib
import json
import re
import subprocess
import threading
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
from uuid import uuid4

from .model import FilamentSpec, config_text

# Matplotlib's font and rendering state is shared by threads in the MCP process.
_render_lock = threading.Lock()


def _save(directory: Path, manifest: dict) -> None:
    pending = directory / "manifest.tmp"
    pending.write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    pending.replace(directory / "manifest.json")


def prepare_run(root: Path, spec: FilamentSpec) -> dict:
    directory = root / uuid4().hex
    directory.mkdir(parents=True, mode=0o700)
    config = config_text(spec)
    (directory / "config.cym").write_bytes(config.encode())
    manifest = {
        "run_id": directory.name,
        "state": "prepared",
        "created_utc": datetime.now(UTC).isoformat(),
        "model": spec.model_dump(),
        "config_sha256": hashlib.sha256(config.encode()).hexdigest(),
    }
    _save(directory, manifest)
    return {**manifest, "directory": str(directory), "config": config}


def run_directory(root: Path, run_id: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", run_id):
        raise ValueError("Use the run_id returned by prepare.")
    directory = root / run_id
    if not (directory / "manifest.json").is_file():
        raise ValueError(f"Unknown run {run_id} in {root}.")
    return directory


def _manifest(directory: Path) -> dict:
    return json.loads((directory / "manifest.json").read_text(encoding="utf-8"))


def status_run(directory: Path) -> dict:
    state = _manifest(directory)
    if state["state"] == "running":
        # A crashed server releases its OS lock, even if it never wrote a final state.
        with (directory / ".lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return state
            state = _manifest(directory)
            if state["state"] == "running":
                state.update(state="failed", error="Run interrupted. Prepare a new run to retry.")
                _save(directory, state)
    return state


def _engine() -> tuple[Path, str]:
    try:
        package = distribution("cytosim")
    except PackageNotFoundError as exc:
        raise RuntimeError("Install conda-forge cytosim=1.0.5 in the server environment.") from exc
    if package.version != "1.0.5":
        raise RuntimeError(f"Expected Cytosim 1.0.5, found {package.version}.")
    # The package's sim2D launcher discards the native process exit status.
    executable = Path(package.locate_file("pycytosim/wrapped_sim2D"))
    if not executable.is_file():
        raise RuntimeError(f"The Cytosim 2D executable is missing from {package.locate_file('')}.")
    return executable, package.version


def execute_run(directory: Path) -> dict:
    """Run once. A duplicate call returns the existing run's state."""
    with (directory / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return _manifest(directory)
        manifest = _manifest(directory)
        if manifest["state"] == "running":
            manifest.update(state="failed", error="Run interrupted. Prepare a new run to retry.")
            _save(directory, manifest)
        if manifest["state"] != "prepared":
            return manifest
        manifest.update(state="running", started_utc=datetime.now(UTC).isoformat())
        _save(directory, manifest)
        try:
            spec = FilamentSpec.model_validate(manifest["model"])
            if (directory / "config.cym").read_bytes() != config_text(spec).encode():
                raise ValueError("Prepared configuration has changed. Prepare a new run.")
            exe, version = _engine()
            # 1.0.5 initializes the RNG before it reads the configuration file.
            arguments = [f"random_seed={spec.seed}", "config.cym"]
            info = subprocess.run(
                [exe, "info"],
                cwd=directory,
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            manifest.update(
                engine={
                    "name": "Cytosim",
                    "package_version": version,
                    "build": (info.stdout + info.stderr).strip(),
                    "binary_sha256": hashlib.sha256(exe.read_bytes()).hexdigest(),
                    "command": [exe.name, *arguments],
                },
            )
            _save(directory, manifest)
            with (
                (directory / "stdout.log").open("wb") as out,
                (directory / "stderr.log").open("wb") as err,
            ):
                finished = subprocess.run(
                    [exe, *arguments],
                    cwd=directory,
                    stdout=out,
                    stderr=err,
                    timeout=120,
                    check=False,
                )
            manifest["exit_code"] = finished.returncode
            if finished.returncode:
                raise RuntimeError(
                    f"Cytosim exited with code {finished.returncode}. See stderr.log and messages.cmo."
                )
            for name in ("objects.cmo", "properties.cmp", "messages.cmo"):
                if not (directory / name).stat().st_size:
                    raise ValueError(f"Cytosim produced an empty {name}.")
            times = [i * spec.sample_interval_s for i in range(spec.frame_count)]
            with _render_lock:
                # Import only when rendering: a first-time font scan can delay MCP startup.
                from .results import generate_results

                metrics = generate_results(directory, spec.length_um, times)
            manifest["measurements"] = metrics
            if not metrics["fixed_length_verified"]:
                raise ValueError("Measured contour length exceeded tolerance. See length.csv.")
            manifest["state"] = "complete"
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            manifest.update(state="failed", error=str(exc))
        manifest["finished_utc"] = datetime.now(UTC).isoformat()
        _save(directory, manifest)
        return manifest
