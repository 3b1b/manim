"""Run every benchmark and write benchmarks/baseline_python.json."""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

BENCHMARKS = Path(__file__).resolve().parent
if str(BENCHMARKS) not in sys.path:
    sys.path.insert(0, str(BENCHMARKS))

from common import machine_info, write_json  # noqa: E402
import bench_field_lines  # noqa: E402
import bench_implicit_surface  # noqa: E402
import bench_import  # noqa: E402
import bench_renderer  # noqa: E402
import bench_timeline  # noqa: E402

BENCHMARKS_MAP = {
    "field_lines": bench_field_lines,
    "implicit_surface": bench_implicit_surface,
    "timeline": bench_timeline,
    "renderer": bench_renderer,
    "import": bench_import,
}


def update_readme_machine(machine: dict) -> None:
    readme = BENCHMARKS / "README.md"
    if not readme.exists():
        return
    text = readme.read_text(encoding="utf-8")
    start = "<!-- machine:start -->"
    end = "<!-- machine:end -->"
    block = (
        f"{start}\n"
        f"- Platform: {machine['platform']}\n"
        f"- Processor: {machine['processor']}\n"
        f"- CPU count: {machine['cpu_count']}\n"
        f"- Python: {machine['python']} ({machine['python_implementation']})\n"
        f"{end}"
    )
    if start in text and end in text:
        before = text.split(start)[0]
        after = text.split(end, 1)[1]
        readme.write_text(before + block + after, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        default=str(BENCHMARKS / "baseline_python.json"),
        help="JSON file to write",
    )
    parser.add_argument(
        "--only",
        nargs="+",
        default=[],
        choices=list(BENCHMARKS_MAP),
        help="run only these benchmarks",
    )
    args = parser.parse_args()

    selected = args.only or list(BENCHMARKS_MAP)
    machine = machine_info()
    payload = {
        "recorded_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "engine": "python",
        "machine": machine,
        "results": {},
    }
    for name in selected:
        print(f"Running benchmark: {name}", flush=True)
        payload["results"][name] = BENCHMARKS_MAP[name].run()

    write_json(args.out, payload)
    if not args.only:
        update_readme_machine(machine)
    print(json.dumps(payload, indent=2))
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
