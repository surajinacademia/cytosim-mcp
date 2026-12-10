"""A passive 2D filament of fixed contour length in a viscous fluid."""

from decimal import Decimal
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FilamentSpec(BaseModel):
    """One initially straight filament, centered at the origin along the x-axis."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)

    length_um: float = Field(5.0, ge=0.05, le=50, description="Contour length (µm).")
    duration_s: float = Field(1.0, ge=0.0001, le=30, description="Run duration (s).")
    time_step_s: float = Field(0.005, ge=0.0001, le=0.1, description="Integration step (s).")
    sample_interval_s: float = Field(
        0.05, ge=0.0001, le=30, description="Time between saved states (s), starting at zero."
    )
    seed: int = Field(1, ge=1, le=2**32 - 1, description="Nonzero Cytosim random seed.")
    rigidity_pn_um2: float = Field(0.1, gt=0, description="Bending rigidity (pN µm²).")
    segmentation_um: float = Field(
        0.25, ge=0.001, le=25, description="Target segment length (µm)."
    )
    viscosity_pa_s: float = Field(0.02, gt=0, description="Solvent viscosity (Pa s).")
    thermal_energy_pn_um: float = Field(
        0.0042, ge=0, description="Thermal energy kT (pN µm). Zero disables thermal noise."
    )

    @model_validator(mode="after")
    def check_discretization(self) -> Self:
        # Decimal preserves the requested output times across binary float roundoff.
        duration = Decimal(str(self.duration_s))
        interval = Decimal(str(self.sample_interval_s))
        step = Decimal(str(self.time_step_s))
        if interval % step or duration % interval:
            raise ValueError(
                "sample_interval_s must be a whole number of time steps and "
                "duration_s must be a whole number of sample intervals"
            )
        if self.steps > 50_000 or self.frame_count > 201:
            raise ValueError("Supported budgets are 50000 integration steps and 201 saved frames.")
        if not 2 <= self.length_um / self.segmentation_um <= 128:
            raise ValueError("Choose segmentation_um to give between 2 and 128 segments.")
        return self

    @property
    def steps(self) -> int:
        return round(self.duration_s / self.time_step_s)

    @property
    def frame_count(self) -> int:
        return 1 + round(self.duration_s / self.sample_interval_s)


def config_text(spec: FilamentSpec) -> str:
    """Generate an inspectable, self-contained Cytosim 1.0.5 configuration."""
    steps_per_sample = spec.steps // (spec.frame_count - 1)
    # Cytosim uses the thermal displacement to scale its default solver tolerance.
    # At kT=0 the solver requires an explicit, small absolute tolerance instead.
    solver_tolerance = 1e-5 if spec.thermal_energy_pn_um == 0 else 0.05
    return f"""% One passive, fixed-contour-length filament in the unconfined plane.
% Cytosim units: micrometers, seconds and piconewtons.
% Replay with: sim2D random_seed={spec.seed} config.cym
set simul system
{{
    dimension = 2
    time_step = {spec.time_step_s}
    viscosity = {spec.viscosity_pa_s}
    kT = {spec.thermal_energy_pn_um}
    tolerance = {solver_tolerance}
    random_seed = {spec.seed}
    % There are no binding partners. A coarse search grid covers the reference region.
    binding_grid_step = {spec.length_um}
}}

% The space supplies a reference region. The filament experiences no wall force.
set space region {{ shape = sphere }}
new region {{ radius = {spec.length_um} }}

set fiber filament
{{
    activity = none
    rigidity = {spec.rigidity_pn_um2}
    segmentation = {spec.segmentation_um}
    confine = off
}}
new filament
{{
    length = {spec.length_um}
    position = 0 0
    direction = 1 0
}}

% Save the initial state once. Each following run writes only its final state.
export objects objects.cmo {{ append = 0 }}
report fiber length.txt {{ precision = 10; append = 0 }}
report fiber:points points.txt {{ precision = 10; append = 0 }}
repeat {spec.frame_count - 1}
{{
    run {steps_per_sample} system {{ nb_frames = 1 }}
    report fiber length.txt {{ precision = 10 }}
    report fiber:points points.txt {{ precision = 10 }}
}}
"""
