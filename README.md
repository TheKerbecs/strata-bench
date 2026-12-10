# strata-bench

Benchmarks for local LLM servers. Built to compare quants of Qwen4-35B-A3B on Strata,
but `bench.py` works against any OpenAI-compatible server that returns llama.cpp-style `timings`.

| Script | What it does |
|---|---|
| `bench.py` | One user: speed at 4K / 32K / 128K, 9 needle tests up to 200K tokens, GSM8K-200, one image check. |
| `serve1.py` | Starts an installed Strata model on its own port at 1M context, runs `bench.py`, stops it. |
| `conc_max.py` | N users at once: finds the largest per-user context that starts cleanly and where every user still finds its needle. |
| `compare.py` | Prints the difference between two `bench.py` result files. |

Python 3.9+, standard library only.

## Corpus

The long-context tests need a plain-text file of at least 800 KB. Any long English text works. Put it next to the
scripts as `corpus.txt`, or point `BENCH_CORPUS` at it.

`CPT` (characters per token) in the scripts is 3.73, measured on English Markdown docs. Check `pn` in the output: if the
prompt token counts are far from 4000 / 32000 / 128000, set `CPT` to `characters / pn`.

## Benchmark a server

```sh
BENCH_KEY=... python3 bench.py q4 http://127.0.0.1:8080 q4.jsonl
```

This takes about 25 minutes on a 12 GB GPU. Each measurement is one JSON line in `q4.jsonl`.

## Compare two models

```sh
python3 compare.py q4.jsonl iq3.jsonl
```

## Benchmark a Strata model without touching the running server

```sh
python3 serve1.py iq3 ~/.local/share/strata/install/<model>.json iq3.jsonl [--ple /path/to/ngram.gguf]
```

The test server runs on port 8191 (`--port` to change). Logs land next to the result file. Stop the production server
first if both do not fit on the GPU.

## Find the max context for N users

```sh
python3 conc_max.py iq3 ~/.local/share/strata/install/<model>.json results/ 3
```

It tries 1M, 768K, 512K, 384K, 256K, 192K and 128K per user (`--ctx` to change) and stops at the first that passes.
An attempt fails when:

- the engine exits or logs a memory warning,
- free RAM stays under 1.5 GiB while it starts (the machine is swapping),
- it is not ready after 15 minutes,
- a user does not find its code word in round B.

Results go to `results/iq3-p3.json`.

## Example

RTX 4070 12 GB, 62 GB RAM, 1M context, Strata engine 0.1.77, one user:

| | UD-Q4_K_XL | GSQ-RCO IQ3_S |
|---|---|---|
| Prompt tok/s (mean of 4K / 32K / 128K) | 3269 | 3594 |
| Generation tok/s | 122.7 | 147.3 |
| GSM8K-200 | 197 | 196 |
| Needles | 9/9 | 9/9 |
| Image | pass | pass |

## Data

`data/gsm8k-200.json` is 200 questions from the [GSM8K](https://github.com/openai/grade-school-math) test set (MIT).
`data/test-image.png` is a red square with "73" next to a blue circle.

## License

MIT
