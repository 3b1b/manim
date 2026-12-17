# Benchmarks

These scripts record the Python engine baseline before the gradual Rust port.
They use warmup plus repeated `time.perf_counter` runs and report the median
time in milliseconds.

Run every benchmark and write `benchmarks/baseline_python.json`:

```sh
uv run python benchmarks/run_benchmarks.py
```

Run one benchmark directly:

```sh
uv run python benchmarks/bench_field_lines.py
uv run python benchmarks/bench_implicit_surface.py
uv run python benchmarks/bench_timeline.py
uv run python benchmarks/bench_renderer.py
uv run python benchmarks/bench_import.py
```

- `bench_field_lines.py`: dipole `FieldLines` fast/accurate trace, full build
  and `refresh()`.
- `bench_implicit_surface.py`: gyroid 32 rebuild, gyroid 96^3 sampling and
  marching-cubes kernel, trefoil resolution 44 rebuild.
- `bench_timeline.py`: `SceneState` recording and timeline seek restore on a
  busy scene with 60 shapes.
- `bench_renderer.py`: frame capture CPU time for a text-heavy scene and a
  moving object. It records a `skipped` entry when no GPU adapter is available.
- `bench_import.py`: Typst, LaTeX and SVG import, cold and cached. Missing
  optional tools are recorded as skipped.

The JSON file includes the machine description that was recorded for the
baseline. The machine block in this file is updated by `run_benchmarks.py`.

## Baseline machine

<!-- machine:start -->
- Platform: Windows-11-10.0.26100-SP0
- Processor: AMD64 Family 25 Model 68 Stepping 1, AuthenticAMD
- CPU count: 16
- Python: 3.12.14 (CPython)
<!-- machine:end -->
