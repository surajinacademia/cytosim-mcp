import fcntl
from pathlib import Path

import pytest
from pydantic import ValidationError

from cytosim_mcp.native import (
    NativeSpec,
    execute_native,
    execution_surface,
    native_config,
    prepare_native,
)
from cytosim_mcp.workflow import status_run

REGION = "set space cell { shape = sphere }\nnew cell { radius = 2 }\n"


def test_disk_is_dimension_specific():
    assert "disc" not in execution_surface(2)["space_shapes"]
    assert "disc" in execution_surface(3)["space_shapes"]
    with pytest.raises(ValidationError, match="2D disk"):
        NativeSpec(declarations=REGION.replace("sphere", "disc"))


def test_couple_head_fields_match_native_parser():
    fields = execution_surface()["set"]["couple"]
    assert {"hand1", "hand2"} <= set(fields)
    assert "hands" not in fields


ACTIN = """
set fiber actin { rigidity = 0.08; segmentation = 0.2 }
set hand walking { activity = move; binding = 4, 0.04; unbinding = 0.8, inf;
                   stall_force = 3; unloaded_speed = 0.65 }
set couple motor { hand1 = walking; hand2 = walking; stiffness = 15; diffusion = 0.5 }
new actin { length = 2.4; position = POSITION1; direction = DIRECTION1 }
new actin { length = 2.4; position = POSITION2; direction = DIRECTION2 }
new 1 motor { attach1 = fiber1, 0, center; attach2 = fiber2, 0, center }
"""


@pytest.mark.parametrize("dimension", [2, 3])
def test_native_seeded_state_and_outputs(tmp_path, dimension):
    suffix = "" if dimension == 2 else " 0"
    model = ACTIN
    for label, value in {
        "POSITION1": "0 0",
        "POSITION2": "0 0.02",
        "DIRECTION1": "1 0",
        "DIRECTION2": "-1 0",
    }.items():
        model = model.replace(label, value + suffix)
    spec = NativeSpec(
        declarations=REGION + model,
        dimension=dimension,
        duration_s=0.002,
        sample_interval_s=0.001,
        seed=47,
    )
    prepared = prepare_native(tmp_path, spec)
    directory = Path(prepared["directory"])
    with (directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert execute_native(directory)["state"] == "prepared"
    result = execute_native(directory)
    assert result["state"] == "complete", result
    assert result["engine"]["command"] == [
        f"wrapped_sim{dimension}D",
        "random_seed=47",
        "config.cym",
    ]
    assert all((directory / name).is_file() for name in result["artifacts"])
    couples = (directory / "couples.txt").read_text()
    assert couples.count("% time ") == 3
    first = next(
        line.split() for line in couples.splitlines() if line.strip() and not line.startswith("%")
    )
    assert int(first[3 + dimension]) == 1 and int(first[5 + dimension]) == 2
    assert status_run(directory) == execute_native(directory) == result


@pytest.mark.parametrize(
    "fragment",
    [
        "run 10 system",
        "read other.cym",
        "set event evt { activity=run }",
        "set fiber actin { rigidity=1; display=(color=green) }",
        "set space other { shape=mesh }",
        "new cell { radius=1000 }",
        "new cell { radius=../../input }",
        "new cell { radius=2 }\nexport objects out",
        "new 4096 cell",
        "set fiber actin { segmentation=0.00001 }",
    ],
)
def test_only_bounded_literal_declarations(fragment):
    with pytest.raises(ValidationError):
        NativeSpec(declarations=REGION + fragment)


def test_native_schedule_and_source():
    with pytest.raises(ValidationError, match="divisible"):
        NativeSpec(declarations=REGION, duration_s=0.1, sample_interval_s=0.03)
    spec = NativeSpec(declarations=REGION + "% run 900\n")
    assert "repeat 20" in native_config(spec)
    assert "run 900" not in native_config(spec)


def test_rendering_requires_clean_native_run(tmp_path):
    # Stiffness is a recognized option for some hand activities, and unused for a passive binder.
    declarations = REGION + "set hand binder { binding=4,0.04; unbinding=0.8,inf; stiffness=3 }"
    spec = NativeSpec(declarations=declarations, duration_s=0.001, sample_interval_s=0.001)
    directory = Path(prepare_native(tmp_path, spec)["directory"])
    result = execute_native(directory)
    assert result["state"] == "failed"
    assert "stiffness" in result["error"] and "warning" in result["error"].lower()
    assert not (directory / "trajectory.gif").exists()


def test_native_preserves_a_manually_changed_configuration(tmp_path):
    directory = Path(prepare_native(tmp_path, NativeSpec(declarations=REGION))["directory"])
    (directory / "config.cym").write_text("% manual change\n")
    assert "configuration changed" in execute_native(directory)["error"]
    assert (directory / "config.cym").read_text() == "% manual change\n"
