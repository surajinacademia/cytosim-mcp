import pytest
from pydantic import ValidationError

from cytosim_mcp.model import FilamentSpec, config_text


def test_fractional_time_grid_has_both_endpoints():
    spec = FilamentSpec(duration_s=0.3, time_step_s=0.005, sample_interval_s=0.1)
    assert (spec.steps, spec.frame_count) == (60, 4)
    text = config_text(spec)
    assert "repeat 3" in text
    assert "run 20 system" in text


@pytest.mark.parametrize(
    "params",
    [
        {"duration_s": 0.14},
        {"sample_interval_s": 0.021},
        {"time_step_s": 0},
        {"seed": 0},
        {"sample_interval_s": 0.005, "duration_s": 1.005},
        {"time_step_s": 0.0001, "duration_s": 6},
        {"segmentation_um": 0.01},
        {"length_um": float("inf")},
        {"number_of_filaments": 2},
    ],
)
def test_rejects_unsupported_specifications(params):
    with pytest.raises(ValidationError):
        FilamentSpec(**params)


def test_single_interval_with_zero_thermal_noise():
    spec = FilamentSpec(length_um=7, duration_s=0.05, thermal_energy_pn_um=0, seed=29)
    assert spec.frame_count == 2
    text = config_text(spec)
    assert "kT = 0.0" in text
    assert "tolerance = 1e-05" in text
    assert "length = 7.0" in text
    assert "random_seed = 29" in text
    assert "repeat 1" in text
    assert text.index("export objects") < text.index("repeat 1")
