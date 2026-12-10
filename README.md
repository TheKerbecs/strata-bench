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

`CPT` (characters per token) in the scripts is 2.8, the low end for English text, so prompts never overshoot. Check
`pn` in the output: if the prompt token counts are far below 4000 / 32000 / 128000, raise `CPT`. Measure on a cold
request: a cached prefix shortens `pn`.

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
- available RAM drops under 8 GiB, or more than 1 GiB is swapped out, at any point (the server is killed at once),
- it is not ready after 15 minutes,
- a user does not find its code word in round B.

Results go to `results/iq3-p3.json`.

`--conv-cache MIB` sets Strata's RAM conversation cache for the test (0 turns it off). Strata sizes it from the RAM by
default, about 13 GiB on a 64 GB PC, and that RAM is not available for the users' context.

## Example

RTX 4070 12 GB, 62 GB RAM, 1M context, Strata engine 0.1.77, one user:

| | UD-Q4_K_XL | GSQ-RCO IQ3_S |
|---|---|---|
| Prompt tok/s (mean of 4K / 32K / 128K) | 3269 | 3594 |
| Generation tok/s | 122.7 | 147.3 |
| GSM8K-200 | 197 | 196 |
| Needles | 9/9 | 9/9 |
| Image | pass | pass |

Largest context per user that `conc_max.py` passed (conversation cache at Strata's default, about 13 GiB):

| Users | UD-Q4_K_XL | GSQ-RCO IQ3_S |
|---|---|---|
| 2 | 384K | 512K |
| 3 | 256K | 384K |
| 4 | 192K | 256K |

With `--conv-cache 0`, IQ3_S passes one step more (2 x 768K, 3 x 512K), but generation is 20-25 % slower: the larger
K/V takes the RAM the engine would use to keep experts out of the SSD.

## Data

`data/gsm8k-200.json` is 200 questions from the [GSM8K](https://github.com/openai/grade-school-math) test set (MIT).
`data/test-image.png` is a red square with "73" next to a blue circle.

## License

MIT
