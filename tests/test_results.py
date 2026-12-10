import csv

import pytest
from PIL import Image

from cytosim_mcp.results import generate_results


def _reports(directory):
    lengths = ["1 1 2.0 0 0 1 0 2 1 0 0", "1 1 2.0 0.5 0.5 1 0 1.414 1 0 0"]
    points = ["1 0 0 0\n1 1 0 0\n1 2 0 0", "1 0 0 0\n1 1 0 0\n1 1 1 0"]
    for file, rows in [("length.txt", lengths), ("points.txt", points)]:
        (directory / file).write_text(
            "".join(f"% time {i}.000000\n\n{row}\n% end\n" for i, row in enumerate(rows))
        )


def test_bent_filament_uses_full_centerline_and_all_frames(tmp_path):
    _reports(tmp_path)
    metrics = generate_results(tmp_path, 2.0, [0.0, 1.0])
    with (tmp_path / "length.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert [float(row["centerline_length_um"]) for row in rows] == [2.0, 2.0]
    assert [float(row["length_um"]) for row in rows] == [2.0, 2.0]
    assert [float(row["time_s"]) for row in rows] == [0.0, 1.0]
    assert metrics["frame_count"] == 2
    assert metrics["fixed_length_verified"]
    with Image.open(tmp_path / "trajectory.gif") as movie:
        assert movie.is_animated
        assert movie.n_frames == 2
    for name in ("trajectory.png", "length.png"):
        with Image.open(tmp_path / name) as image:
            image.verify()


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("% time 1.000000", "% time 2.000000", "reported time"),
        ("1 1 1 0", "2 1 1 0", "identity"),
        ("1 1 1 0", "1 nan 1 0", "nonfinite"),
        ("1 1 1 0", "1 1 1 1 0", "expected 4 columns"),
        ("1 0 0 0\n1 1 0 0\n1 1 1 0", "", "centerline"),
    ],
)
def test_rejects_inconsistent_reports(tmp_path, old, new, message):
    _reports(tmp_path)
    path = tmp_path / "points.txt"
    path.write_text(path.read_text().replace(old, new))
    with pytest.raises(ValueError, match=message):
        generate_results(tmp_path, 2.0, [0.0, 1.0])
    assert not (tmp_path / "length.csv").exists()


def test_geometric_length_mismatch_is_visible(tmp_path):
    _reports(tmp_path)
    path = tmp_path / "points.txt"
    path.write_text(path.read_text().replace("1 1 1 0", "1 1 2 0"))
    metrics = generate_results(tmp_path, 2.0, [0.0, 1.0])
    assert metrics["max_abs_error_um"] == 0
    assert metrics["max_centerline_error_um"] == 1
    assert not metrics["fixed_length_verified"]


@pytest.mark.parametrize(
    ("suffix", "message"),
    [
        ("", "truncated frame"),
        ("% end\n1 3 4 0\n", "data outside a frame"),
    ],
)
def test_requires_complete_delimited_frames(tmp_path, suffix, message):
    _reports(tmp_path)
    path = tmp_path / "points.txt"
    path.write_text(path.read_text().removesuffix("% end\n") + suffix)
    with pytest.raises(ValueError, match=message):
        generate_results(tmp_path, 2.0, [0.0, 1.0])
