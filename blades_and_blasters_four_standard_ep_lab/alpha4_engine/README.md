# Combat Lab 2.0 — Alpha 4

Start with [ALPHA4.md](ALPHA4.md) for the current six-pass changes, validation and known gaps. This is a partial implementation, not a finished simulator. Current inventories and test results have the `alpha4_` prefix; older files below are retained for historical comparison.

---

# Blades & Blasters Combat Lab 2.0 — Alpha 3

Executable development release against the unchanged v0.3.30 rules snapshot. **Partial mechanics; not a finished simulator.** See `ALPHA3.md` for implementation details, known gaps, conventions and test scope. Earlier releases' notes (`ALPHA1_README.md`, `ALPHA2.md`), results, and the original level-scaling lab are retained. Source entry coverage reports distinguish profile data, implemented subsets and outstanding mechanics.

## Run (Python 3.10+, standard library)

```sh
python -m unittest discover -s tests -v
python alpha3_smoke.py
python source_smoke.py
python coverage_report.py
python -m bblab.cli --party alternate --roster rebels --level 12 --profile source --approach generalist --map cover --trials 10 --out trials.csv --trace trace.json
```

Use `--profile source` with `--level` to select source-derived stat profiles. The default level adapter remains the legacy proxy for historical comparisons; omit `--level` for the original partial Level 5 pregens. Source profiles work with all five named parties and four faction budget rosters (`republic`, `droids`, `imperials`, `rebels`). All modes remain partial. `build_profiles.json` describes the 336 source-stat profiles. Profiles do not imply full talent, equipment or ability legality.

`alpha3_results.csv`, `alpha3_routes.json`, and `source_results.csv` contain the final 233 integration battles; `test_results.txt` records all 124 passing tests. Integration output is not balance evidence. Verify the preserved source and legacy archive with `sha256sum -c SHA256SUMS.txt`.
