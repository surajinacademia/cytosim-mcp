# Third-party notices

The [BSD 3-Clause License](LICENSE) covers the original Cytosim MCP wrapper,
documentation and configuration generator. The wrapper calls a separately
installed Cytosim executable and exchanges native configuration and report
files with it. Users install the following dependencies independently.

| Component checked | Use | Terms in the installed distribution |
| --- | --- | --- |
| Cytosim 1.0.5 | Runs the native simulation and produces reports. The reference installer downloads the unmodified source archive separately. | [GNU GPL version 3](licenses/Cytosim.txt). The source release and conda package declare `GPL-3.0-or-later`. |
| MCP Python SDK 1.30.0 | Serves tools and images over the Model Context Protocol | [MIT, Anthropic, PBC](licenses/mcp.txt) |
| Pydantic 2.14.4 | Validates the model specification | [MIT, Pydantic Services Inc. and individual contributors](licenses/pydantic.txt) |
| Matplotlib 3.11.2 | Plots the length trace and filament geometry | [Matplotlib license and included component notices](licenses/matplotlib.txt), including the Matplotlib Development Team and John Hunter |
| Pillow 12.3.0 | Encodes the simulation animation | [MIT-CMU and included component notices](licenses/Pillow.txt), including Secret Labs AB, Fredrik Lundh, Jeffrey A. Clark and contributors |
| FFmpeg (optional external executable) | Encodes the native trajectory GIF as an H.264 MP4 when available | Terms depend on the build. The tested conda-forge FFmpeg 4.3.2 build `ha8417bf_0` declares `GPL-3.0-or-later` and includes libx264. [FFmpeg legal information](https://ffmpeg.org/legal.html) |

## Cytosim developers

The [Cytosim 1.0.5 contributors](https://pypi.org/project/cytosim/1.0.5/#contributors)
are François J. Nédélec, Dietrich Foethke, Cleopatra Kozlowski, Elizabeth
Loughlin, Ludovic Brun, Beat Rupp, Jonathan Ward, Antonio Politi, Andre-Claude
Clapson, Jamie-Li Rickman, Gaelle Letort, Maud Formanek, Manuel Lera-Ramirez,
Serge Dmitrieff and Julio Belmonte.

## Source and license texts

The five license texts are verbatim copies from the tested distributions.
The conda-forge build used the 1.0.5 source archive with SHA-256
`8fc262040ebb6a3589a4ba858e9351500912f78e5fec2236a19f4a75a60de454`.
Its `setup.py` declares GPL version 3 or later, and its `LICENSE.txt` matches
the one installed by conda-forge. Retain upstream copyright notices when
redistributing upstream components. For a distribution that includes a Cytosim
executable, GPLv3 section 6 specifies how to provide its Corresponding Source.
[Cytosim source release](https://pypi.org/project/cytosim/1.0.5/#files)
and [conda-forge recipe](https://github.com/conda-forge/cytosim-feedstock/blob/main/recipe/meta.yaml).

The wrapper ships its own usage notes and a generated index of identifiers, compile guards and source locations. Reference excerpts returned by the MCP come from the separately installed upstream archive and retain the upstream terms. The wrapper distribution includes neither the Cytosim archive nor the FFmpeg executable.

## Runtime inventory

The [tested package inventory](licenses/runtime-inventory.tsv) records the
Python runtime dependencies and conda packages in the macOS arm64 / CPython
3.11 test environment. The Python rows follow enabled dependency markers and
extras. The conda rows preserve package build IDs and include the interpreter
and environment bootstrap packages. Each row records the package-level license.
Wheels can include additional grants for fonts, codecs and native libraries.
The Matplotlib and Pillow notices above retain their complete bundled notices.

When changing versions or distributing an environment, collect the notices for
that exact build. For an environment installed at `.runtime`, the following
commands write review copies to `build/license-review` and include package
versions, license metadata and the license texts found by the Python scanner.

```sh
mkdir -p build/license-review
uvx --from pip-licenses pip-licenses --python .runtime/bin/python \
  --with-system --with-license-file --with-notice-file --no-license-path \
  --format=json --output-file=build/license-review/python-notices.json
.runtime/bin/python - <<'PY' > build/license-review/conda-packages.tsv
import json
import sys
from pathlib import Path

fields = ("name", "version", "build", "license")
print(*fields, sep="\t")
for path in sorted((Path(sys.prefix) / "conda-meta").glob("*.json")):
    package = json.loads(path.read_text())
    print(*(package.get(field, "UNKNOWN") for field in fields), sep="\t")
PY
```

For native components, inspect each installed build's `info/licenses/` in the
conda package cache and the environment's `share/licenses/`. GCC runtime
libraries include the GCC Runtime Library Exception there. SQLite includes
its public-domain dedication in `include/sqlite3.h`. For Python wheels, check
all `.dist-info/licenses/` files and any supplied software bill of materials
under `.dist-info/sboms/`. Resolve missing metadata against the exact upstream
release before bundling dependencies. [Python package license metadata](https://packaging.python.org/en/latest/specifications/core-metadata/#license-file-multiple-use)
and [pip-licenses options](https://github.com/raimon49/pip-licenses#command-line-options).
