import csv

import pytest
from PIL import Image

from cytosim_mcp.native_results import _read_scenes, generate_native_results


def write_frames(directory, name, rows):
    text = "".join(f"% time {time}\n{rows}\n% end\n" for time in (0, 0.1))
    (directory / name).write_text(text)


def setup_reports(directory, dimension=2):
    species = [
        ("simul", "system", {}),
        ("fiber", "track", {"identity": 1}),
        ("hand", "walk", {"identity": 2}),
        ("couple", "motor", {"identity": 1, "hand1": "walk", "hand2": "walk"}),
    ]
    (directory / "properties.cmp").write_text(
        "".join(
            f"set {kind} {name}\n{{\n"
            + "".join(f" {key} = {value};\n" for key, value in attrs.items())
            + "}\n"
            for kind, name, attrs in species
        )
    )
    z = " 0.2" if dimension == 3 else ""
    write_frames(directory, "fibers.txt", "1 7 2 " + "0 " * (2 * dimension + 4))
    write_frames(directory, "points.txt", f"7 -1 0{z} 0\n7 1 0{z} 0")
    write_frames(
        directory,
        "couples.txt",
        f"1 1 1 0 0{z} 7 0.5 7 1.5\n1 2 1 1 0{z} 7 2 0 nan\n1 3 1 0 1{z} 0 nan 0 nan",
    )
    write_frames(directory, "links.txt", f"1 7 2 0.5 0.5 0{z} 15\n1 7 2 1.5 -0.5 0{z} 15")


@pytest.mark.parametrize("dimension", [2, 3])
def test_real_coordinates_states_and_spans(tmp_path, monkeypatch, dimension):
    setup_reports(tmp_path, dimension)
    monkeypatch.setattr("cytosim_mcp.native_results.shutil.which", lambda _: None)
    scenes, _ = _read_scenes(tmp_path, [0, 0.1], dimension)
    assert scenes[0].spans["motor"] == [((-0.5, 0), (0.5, 0))]
    assert scenes[0].fibers["track"][0][-1] == (1, 0)
    result = generate_native_results(tmp_path, [0, 0.1], dimension)
    assert result["peak_doubly_bound_by_species"] == {"motor": 1}
    assert result["peak_bridging_distinct_fibers_by_species"] == {"motor": 0}
    assert (
        result["initial_bridges_by_species"] == result["final_bridges_by_species"] == {"motor": 0}
    )
    assert result["visualization"]["view"] == ("xy projection" if dimension == 3 else "xy plane")
    assert result["visualization"]["doubly_bound_head_spans_across_frames"] == 2
    with (tmp_path / "measurements.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    motor = next(r for r in rows if r["species"] == "motor")
    assert [motor[k] for k in ("count", "unbound", "singly_bound", "doubly_bound")] == [
        "3",
        "1",
        "1",
        "1",
    ]
    with Image.open(tmp_path / "trajectory.gif") as movie:
        assert movie.n_frames == 2
        movie.seek(1)
        movie.load()


def test_no_supported_objects(tmp_path):
    (tmp_path / "properties.cmp").write_text("set simul system\n{\n}\nset bead bead_one\n{\n}\n")
    for filename in ("fibers.txt", "points.txt", "couples.txt", "links.txt"):
        write_frames(tmp_path, filename, "")
    result = generate_native_results(tmp_path, [0, 0.1], 2)
    assert result["artifacts"] == ["measurements.csv"]
    assert result["visualization"]["object_types_shown"] == []
    assert result["visualization"]["other_defined_types"] == ["bead"]


def test_missing_head_position_does_not_imply_missing_couple(tmp_path):
    setup_reports(tmp_path)
    write_frames(tmp_path, "links.txt", "")
    scenes, _ = _read_scenes(tmp_path, [0, 0.1], 2)
    assert not scenes[0].spans["motor"]
    assert scenes[0].couples["motor", 2] == [(0, 0)]


def test_invalid_bound_hand_coordinate(tmp_path):
    setup_reports(tmp_path)
    write_frames(tmp_path, "couples.txt", "1 1 1 0 0 7 nan 0 nan")
    with pytest.raises(ValueError, match="bound-hand abscissa"):
        _read_scenes(tmp_path, [0, 0.1], 2)
