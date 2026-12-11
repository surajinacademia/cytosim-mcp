"""Extract searchable identifiers and line locations from the digest-checked release source."""

import argparse
import json
import re
from functools import partial
from pathlib import Path

from cytosim_mcp.native_reference import DIGEST, source_files


def record(entries, guards, line, kind, name):
    entries.setdefault((kind, name, guards), line)


def build_index(files):
    records = []
    literal = r'"([A-Za-z_][A-Za-z_0-9]*)"'
    for path, lines in sorted(files.items()):
        if not path.startswith("src/sim/") or not path.endswith((".cc", "event_set.h")):
            continue
        text = "\n".join(lines)
        # Preserve line numbers and avoid indexing disabled examples and commented statements.
        text = re.sub(
            r"/\*.*?\*/|//[^\n]*", lambda m: "\n" * m.group().count("\n"), text, flags=re.DOTALL
        )
        stem = Path(path).stem
        group = stem.removesuffix("_prop").removesuffix("_set")
        entries = {}
        guards = []
        who = None
        for n, line in enumerate(text.splitlines(), 1):
            line = line.strip()
            if line.startswith(("#if ", "#ifdef ", "#ifndef ")):
                guards.append(line[1:])
            elif guards and line.startswith("#elif "):
                guards[-1] = line[1:]
            elif guards and line.startswith("#else"):
                guards[-1] = "else of " + guards[-1]
            elif guards and line.startswith("#endif"):
                guards.pop()

            add = partial(record, entries, tuple(guards), n)

            if stem == "parser":
                for value in re.findall(r"\btok\s*==\s*" + literal, line):
                    add("command", value)
            if stem == "simul_report" and 304 <= n <= 524:
                owners = re.findall(r"\bwho\s*==\s*" + literal, line)
                if owners:
                    who = owners[0]
                    add("report", who)
                for value in re.findall(r"\bwhat\s*==\s*" + literal, line):
                    add("report", f"{who}:{value}")
            if stem in {"space_prop", "space_set", "space_dynamic_prop"}:
                for value in re.findall(r"\bs\s*==\s*" + literal, line):
                    add("shape", value)
            if stem == "primitives":
                for value in re.findall(r"\btok\s*==\s*" + literal, line):
                    add("placement", value)
            if stem in {"fiber_set", "couple_set", "hand_prop", "single_prop"}:
                for value in re.findall(r"\b(?:a|activity)\s*==\s*" + literal, line):
                    add("activity", f"{group}:{value}")
            if stem.endswith("_set"):
                for value in re.findall(r"\bcat\s*==\s*" + literal, line):
                    add("object", value)
                if stem == "event_set" and "title()" in line and 'return "event"' in line:
                    add("object", "event")
            if stem in {"simul", "hand_prop"}:
                if stem == "simul" and 'cat == "simul"' in line:
                    add("object", "simul")
                if stem == "hand_prop" and "HandProp::newProperty" in line:
                    add("object", "hand")
            # For enum maps only the literal before the initializer names a setting.
            for call in re.finditer(
                r"\b(?:glos|opt)\.(?:set(?:_block)?|peek|has_key|value|num_values)\s*\(([^;){}]*)",
                line,
            ):
                for key in re.findall(literal, call[1]):
                    add("parameter" if stem.endswith("_prop") else "option", f"{group}.{key}")
        if entries:
            records.append(
                [path, [[kind, name, n, *guards] for (kind, name, guards), n in entries.items()]]
            )
    macro_names = {
        word
        for _, entries in records
        for _, _, _, *guards in entries
        for guard in guards
        for word in re.findall(r"\b[A-Z][A-Z_0-9]+\b", guard)
    }
    definitions = {}
    for name, lines in files.items():
        if not name.startswith("src/") or not name.endswith((".h", ".cc")):
            continue
        for line in lines:
            match = re.fullmatch(r"\s*#define\s+(\w+)\s+(\d+)\s*", line)
            if match and match[1] in macro_names:
                definitions.setdefault(match[1], set()).add(int(match[2]))
    defaults = {
        name: next(iter(values))
        for name, values in sorted(definitions.items())
        if len(values) == 1
    }
    return {"source_sha256": DIGEST, "release_macros": defaults, "records": records}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    destination = parser.parse_args().output
    destination.write_text(json.dumps(build_index(source_files()), separators=(",", ":")) + "\n")
