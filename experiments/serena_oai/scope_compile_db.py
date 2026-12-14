"""Select checked-in source commands for a target and its CMake dependencies."""
import argparse
import json
import shlex
from pathlib import Path


def load(path):
    return json.loads(path.read_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--target", default="nr-uesoftmodem")
    args = parser.parse_args()
    build = args.build.resolve()
    reply = build / ".cmake/api/v1/reply"
    index_files = sorted(reply.glob("index-*.json"))
    if not index_files:
        parser.error("create build/.cmake/api/v1/query/codemodel-v2, then reconfigure CMake")
    codemodel = load(reply / load(index_files[-1])["reply"]["codemodel-v2"]["jsonFile"])
    source = Path(codemodel["paths"]["source"]).resolve()
    if len(codemodel["configurations"]) != 1:
        parser.error("use a single-configuration CMake generator")
    config = codemodel["configurations"][0]
    targets = {entry["id"]: entry for entry in config["targets"]}
    requested = [key for key, entry in targets.items() if entry["name"] == args.target]
    if len(requested) != 1:
        parser.error(f"did not find a unique target named {args.target}")
    pending, visited, object_dirs = requested, set(), set()
    while pending:
        key = pending.pop()
        if key in visited:
            continue
        visited.add(key)
        data = load(reply / targets[key]["jsonFile"])
        object_dirs.add((build / data["paths"]["build"] / "CMakeFiles" / (data["name"] + ".dir")).resolve())
        pending.extend(dep["id"] for dep in data.get("dependencies", []) if dep["id"] in targets)

    def object_path(row):
        value = row.get("output")
        if value:
            return build / value  # CMake's output field is relative to the build root.
        words = row.get("arguments") or shlex.split(row.get("command", ""))
        if "-o" not in words or words.index("-o") == len(words) - 1:
            return None
        return Path(row["directory"]) / words[words.index("-o") + 1]

    selected = []
    for row in load(build / "compile_commands.json"):
        file = (Path(row["directory"]) / row["file"]).resolve()
        if not file.is_relative_to(source) or file.is_relative_to(build) or not file.is_file():
            continue
        obj = object_path(row)
        if obj and any(parent in object_dirs for parent in obj.resolve().parents):
            selected.append(row)
    if not selected:
        parser.error("no compile commands matched the target and checked-in sources")
    args.output.write_text(json.dumps(selected, indent=2) + "\n")
    print(f"{args.target}: {len(selected)} compile commands, {len({row['file'] for row in selected})} source files")


if __name__ == "__main__":
    main()
