"""Discover native Cytosim syntax and the API exported by the installed build."""

import argparse
import hashlib
import json
import operator
import re
import subprocess
import sys
from collections import Counter
from functools import lru_cache
from importlib.metadata import distribution
from importlib.resources import files
from itertools import product
from pathlib import Path

from .native import example_arguments
from .native_reference import (
    DIGEST,
    INSTALL,
    SOURCE_URL,
    VERSION,
    archive_path,
    install,
    page,
    reference,
)

__all__ = ["discover", "reference"]

SKILL_DIR = files(__package__).joinpath("skills", "cytosim-physics")

# Original usage notes. Upper-case placeholders in the examples stand for caller-supplied values.
GUIDES = [
    (
        "Filament geometry and polarity",
        (
            "actin tracks filament microtubule filament length horizontal antiparallel geometry "
            "placement coordinates position contour segmentation fiber"
        ),
        (
            "Define a fixed-length species with set fiber NAME { activity = none; rigidity = R; "
            "segmentation = DS; }. R is in pN µm² and DS in µm. Instantiate each straight track "
            "with new NAME { length = L; position = X Y; direction = DX DY; }. Position is its "
            "center and direction points from minus to plus. Separate coordinates with spaces. "
            "Omit confine for free filaments."
        ),
        ["src/sim/fiber_prop.cc", "src/sim/interface.cc:189", "src/sim/primitives.cc"],
    ),
    (
        "Passive heads and moving motor heads",
        (
            "actin myosin motors crosslink crosslinker linker passive head moving motor binding "
            "detachment kinetics plus minus walking actomyosin"
        ),
        (
            "A continuous plus- or minus-end motor uses set hand NAME { activity = move; binding "
            "= ON_RATE, REACH; unbinding = OFF_RATE, FORCE_SCALE; unloaded_speed = V; stall_force "
            "= F; }. The rates are in 1/s, REACH in µm, V in µm/s, and F in pN. Positive V is "
            "plus-end directed. Use inf for force-independent detachment. A passive head uses "
            "activity = bind and omits motor parameters. The separate activity walk is a discrete "
            "lattice walker."
        ),
        [
            "src/sim/hand_prop.cc:94",
            "src/sim/hand_prop.cc:180",
            "src/sim/hands/motor_prop.cc",
            "src/sim/hands/walker_prop.h",
        ],
    ),
    (
        "Two-headed myosin and passive crosslinkers",
        (
            "actomyosin actin myosin crosslinkers crosslinks linkers motors couple heads "
            "diffusion spring stiffness species"
        ),
        (
            "Define each head first. Define a two-headed species with set couple NAME { hand1 = "
            "HEAD_A; hand2 = HEAD_B; stiffness = K; diffusion = D; }. K is in pN/µm and D is in "
            "µm²/s. Use the same moving head twice for a two-headed motor or the same passive "
            "head twice for a passive linker. new COUNT NAME creates freely diffusing complexes; "
            "explicit initial attachments can instead be supplied to new."
        ),
        ["src/sim/couple_prop.cc:58", "src/sim/couple_set.cc:280"],
    ),
    (
        "Prebound crosslinkers and motors",
        (
            "prebound pre-bound preattached attached bound initial attachment attach1 attach2 "
            "crosslinker myosin motor bridging antiparallel actin position fiber1 fiber2"
        ),
        (
            "Create the filaments before their complexes. To start a couple bridging two existing "
            "tracks, use new NAME { attach1 = fiber1, A, center; attach2 = fiber2, B, center; }. "
            "fiber1 and fiber2 select native object IDs. A and B are signed distances in µm along "
            "the respective minus-to-plus axes, measured from each center. Opposite polarities "
            "reverse the sign for the same world displacement from aligned centers. The reference "
            "can also be minus_end or plus_end. Separate the fiber selector, abscissa and "
            "reference with commas. Repeat new for different attachment sites."
        ),
        ["src/sim/couple_set.cc:280", "src/sim/fiber_set.cc:558", "src/sim/object_set.cc:347"],
    ),
    (
        "Spaces and physical units",
        (
            "space sphere circle chamber geometry box periodic radius units time seconds friction "
            "drag kT viscosity thermal energy temperature"
        ),
        (
            "Define a circular 2D or spherical 3D reference space with set space NAME { shape = "
            "sphere; } and new NAME { radius = R; }. Lengths are in µm, time in seconds, forces "
            "in pN, thermal energy in pN µm, and viscosity in Pa s. An object's confine setting "
            "determines how it interacts with the space."
        ),
        ["src/sim/space_prop.cc:95", "src/sim/simul_prop.h", "README.md"],
    ),
    (
        "Daughter filament branch angle",
        "branching branch_angle nucleation nucleator daughter arp2/3 fork angle torque cortex",
        (
            "In this source release the nucleating hand reads branch_angle (alias "
            "nucleation_angle) in radians. With a partner head bound to the mother filament, it "
            "uses this angle when initializing the daughter unless random branch direction "
            "selects a new angle. The fork couple's torque = ANGULAR_STIFFNESS, REST_ANGLE "
            "controls its mechanical equilibrium angle. Check native diagnostics and resolved "
            "properties for a particular input."
        ),
        [
            "src/sim/hands/nucleator_prop.cc:54",
            "src/sim/hands/nucleator.cc:36",
            "src/sim/couples/fork_prop.cc:35",
        ],
    ),
    (
        "Reporting positions and binding states",
        (
            "trajectory visual rendering plot movie observable measure statistics report contour "
            "length fiber points couple state links"
        ),
        (
            "Native report fiber lists each filament. report fiber:points gives its centerline. "
            "Use couple:state for each complex's attachment state, and couple:link for links that "
            "bind two tracks. The source lists the additional report selectors and fields."
        ),
        ["src/sim/simul_report.cc:309", "src/sim/simul_report.cc:435"],
    ),
]


@lru_cache(maxsize=1)
def _index():
    index = json.loads(files(__package__).joinpath("native_index.json").read_text())
    if index["source_sha256"] != DIGEST:
        raise RuntimeError("Native symbol index and source release differ.")
    return index


def _guard_status(guards, build_flags):
    operators = {
        "<": operator.lt,
        "<=": operator.le,
        "==": operator.eq,
        ">=": operator.ge,
        ">": operator.gt,
    }
    for guard in guards:
        match = re.fullmatch(
            r"(?:if|elif)\s+\(?\s*(\w+)(?:\s*(<=|<|==|>=|>)\s*(\d+))?\s*\)?", guard
        )
        if not match:
            continue
        macro, op, bound = match.groups()
        if macro in build_flags:
            value, evidence = build_flags[macro], "installed build"
        elif macro in _index()["release_macros"]:
            value, evidence = _index()["release_macros"][macro], "release source defaults"
        elif macro.isdecimal():
            value, evidence = int(macro), "literal release guard"
        else:
            continue
        if not (operators[op](value, int(bound)) if op else bool(value)):
            return f"Excluded at this source location by {evidence} ({macro} = {value})."
    return None


@lru_cache(maxsize=2)
def _native_rows(dimension):
    build_flags = _runtime(dimension)[0]["compile_flags"]
    rows = []
    for path, entries in _index()["records"]:
        for category, name, line, *guards in entries:
            row = {
                "category": category,
                "name": name,
                "source": f"{path}:{line}",
                "evidence": "release source",
            }
            if guards:
                row["compile_guards"] = guards
            excluded = _guard_status(guards, build_flags)
            if category == "shape" and name == "ring" and dimension == 2:
                excluded = "The ring constructor requires 3D (src/sim/spaces/space_ring.cc:14)."
            if (
                name in {"fiber.lattice", "fiber.lattice_unit", "fiber.save_lattice"}
                and category == "parameter"
            ):
                row["activation_requires"] = "FIBER_HAS_LATTICE (src/sim/fiber_prop.cc:616)"
                if build_flags.get("FIBER_HAS_LATTICE") == 0:
                    excluded = "The parser accepts lattice settings. This executable rejects enabling a fiber lattice (FIBER_HAS_LATTICE = 0)."
            if excluded:
                row["availability"] = excluded
            rows.append(row)
    return rows


# Import each dimension in its own interpreter. Some pybind releases register shared type names.
_INSPECT = """import importlib, json, sys
module = importlib.import_module(sys.argv[1])
entries = []
for name in sorted(n for n in dir(module) if not n.startswith('_')):
    value = getattr(module, name)
    entry = {'name': name, 'kind': type(value).__name__}
    if isinstance(value, type):
        entry['members'] = sorted(n for n in dir(value) if not n.startswith('_'))
    entries.append(entry)
print(json.dumps(entries))
"""


@lru_cache(maxsize=2)
def _runtime(dimension):
    if dimension not in (2, 3):
        raise ValueError("Choose the installed binary dimension 2 or 3.")
    package = distribution("cytosim")
    if package.version != VERSION:
        raise ValueError(
            f"Installed Cytosim {package.version} differs from source index {VERSION}."
        )
    executable = Path(package.locate_file(f"pycytosim/wrapped_sim{dimension}D"))
    info = subprocess.run(
        [executable, "info"], check=True, capture_output=True, text=True, timeout=10
    )
    module = f"cytosim{dimension}D"
    exposed = subprocess.run(
        [sys.executable, "-I", "-c", _INSPECT, module],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    rows = [
        {"category": "python", "evidence": f"installed {module} module", **entry}
        for entry in json.loads(exposed.stdout)
    ]
    labels = {
        "Dimension": "DIM",
        "Periodic": "ENABLE_PERIODIC_BOUNDARIES",
        "AttachPool": "POOL_UNATTACHED",
        "lattice": "FIBER_HAS_LATTICE",
        "density": "FIBER_HAS_DENSITY",
        "family": "FIBER_HAS_FAMILY",
        "glue": "FIBER_HAS_GLUE",
        "bind_closest": "BIND_CLOSEST_FIBER",
    }
    flags = {
        macro: int(m[1])
        for label, macro in labels.items()
        if (m := re.search(rf"\b{label} (\d+)", info.stdout))
    }
    return {
        "version": package.version,
        "dimension": dimension,
        "binary": executable.name,
        "compile_flags": flags,
        "binary_sha256": hashlib.sha256(executable.read_bytes()).hexdigest(),
        "info": info.stdout.strip(),
    }, rows


def discover(
    query: str = "", category: str = "", offset: int = 0, limit: int = 12, dimension: int = 2
) -> dict:
    """Browse the installed build, search physics concepts or symbols, and page by category."""
    build, bindings = _runtime(dimension)
    guides = [
        {
            "category": "guide",
            "name": name,
            "search_terms": tags,
            "syntax": syntax,
            "source": source,
            "evidence": "usage notes linked to release source",
        }
        for name, tags, syntax, source in GUIDES
    ]
    tool = {
        "category": "tool",
        "name": "prepare_native",
        "evidence": "installed MCP interface",
        "search_terms": "prepare_native spec example input arguments declarations schema",
        "syntax": "Pass one spec object. Put all set/new declarations in the declarations string "
        "and all numeric simulation settings alongside it inside spec. "
        "Use discover(category='execution') for the accepted fields and full schema.",
        "example_arguments": example_arguments(dimension),
    }
    examples = [
        {
            "category": "example",
            "name": "Single fixed-length filament",
            "search_terms": "passive fiber bending fixed contour",
            "evidence": "bundled runnable MCP example",
            "example_arguments": example_arguments(dimension),
            "verify": "In measurements.csv, expect one filament with total_contour_length_um = 1 "
            "at each saved time.",
        }
    ]
    if dimension == 2:
        examples.append(
            {
                "category": "example",
                "name": "Two antiparallel actin filaments bridged by myosin",
                "search_terms": "motor bridge prebound stepping walking sliding actomyosin",
                "evidence": "bundled runnable MCP example",
                "assumptions": "Two 2.4 µm fixed-length free filaments and one initially bound "
                "two-headed motor. Thermal noise, spontaneous binding and detachment are off.",
                "example_arguments": {
                    "spec": {
                        "declarations": SKILL_DIR.joinpath(
                            "examples", "actin-myosin.cym"
                        ).read_text(encoding="utf-8"),
                        "dimension": 2,
                        "time_step_s": 0.001,
                        "duration_s": 0.1,
                        "sample_interval_s": 0.01,
                        "thermal_energy_pn_um": 0,
                        "viscosity_pa_s": 0.1,
                        "binding_grid_step_um": 0.1,
                        "seed": 17,
                    }
                },
                "verify": "Expect 11 frames and one myosin bridging two distinct filament IDs "
                "throughout. In couples.txt both head abscissas should increase. "
                "The two actin contour lengths should sum to 4.8 µm.",
            }
        )
        examples.append(
            {
                "category": "example",
                "name": "Actin–myosin pinwheel",
                "search_terms": "actomyosin ring pattern formation tangential filaments",
                "evidence": "bundled runnable MCP example",
                "assumptions": "Twelve free-ended filaments start tangent to a circle in 2D. "
                "One myosin connects each pair of neighbors. Thermal noise and turnover are off.",
                "example_arguments": {
                    "spec": {
                        "declarations": SKILL_DIR.joinpath("examples", "pinwheel.cym").read_text(
                            encoding="utf-8"
                        ),
                        "dimension": 2,
                        "duration_s": 2,
                        "time_step_s": 0.002,
                        "sample_interval_s": 0.04,
                        "thermal_energy_pn_um": 0,
                        "viscosity_pa_s": 0.04,
                        "seed": 1047,
                    }
                },
                "verify": "In points.txt, take the last point of each filament at each time. "
                "Its distance from the origin, averaged over all filaments, should fall from "
                "2.16 to 1.24 µm. Setting unloaded_speed to zero keeps it at 2.16 µm. "
                "Expect 12 bridges throughout both runs.",
            }
        )
    rows = guides + [tool] + examples + _native_rows(dimension) + bindings
    counts = dict(sorted(Counter(row["category"] for row in rows).items()))
    category = category.lower().strip()
    if category and category not in counts:
        raise ValueError("Choose a category from: " + ", ".join(counts))
    if category:
        rows = [row for row in rows if row["category"] == category]
    words = {
        w
        for w in re.findall(r"[\w:]+", query.casefold())
        if w not in {"a", "an", "and", "for", "how", "i", "in", "of", "the", "to", "with"}
    }
    if words:
        ranked = []
        for row in rows:
            name = row["name"].casefold()
            title_words = set(re.findall(r"\w+", name)) | {name}
            if row["category"] in {"parameter", "option"}:
                title_words.add(name.replace(".", ":"))
            other = set(
                re.findall(
                    r"\w+",
                    " ".join([row.get("search_terms", ""), *row.get("members", [])]).casefold(),
                )
            )
            # Native report selectors accept a trailing s on both sides of the colon.
            if row["category"] == "report":
                title_words.update(
                    ":".join(combination)
                    for combination in product(*[(v, v + "s") for v in name.split(":")])
                )
            score = sum(4 * (w in title_words or w in other) + (w in title_words) for w in words)
            if query.strip().casefold() == name:
                score += 8
            if score:
                ranked.append((score, row))
        rows = [row for _, row in sorted(ranked, key=lambda item: -item[0])]
    result = page(rows, offset, limit)
    result["items"] = [
        {k: v for k, v in row.items() if k != "search_terms"} for row in result["items"]
    ]
    return {
        "build": build,
        "categories": counts,
        "reference": {
            "release_url": SOURCE_URL,
            "sha256": DIGEST,
            "archive_present": archive_path().is_file(),
            "install": INSTALL,
            "tool": "read_reference",
        },
        "scope": "Python entries were introspected in this installation. Native entries locate parser cases and literal settings in the matching source release; compile guards, dimensions, and runtime requirements may apply. Use read_reference to search every upstream text file, including forms absent from the symbol index. Consult the MCP execution tool schema for its supported inputs.",
        **result,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--install-reference", required=True, action="store_true")
    cli.add_argument(
        "--archive", type=Path, help="Install a previously downloaded source archive."
    )
    args = cli.parse_args()
    print(install(args.archive))
