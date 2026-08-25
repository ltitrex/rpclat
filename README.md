# rpclat

A small JSON-RPC probe for comparing endpoint latency and block freshness. It reads a text file of endpoint names and URLs, sends `eth_blockNumber`, and reports p50/p95 latency plus the gap from the best block seen.

```sh
python -m rpclat endpoints.txt --samples 5
```

Each line in `endpoints.txt` is `name url` or `name=url`. Blank lines and `#` comments are skipped.

Add `--db history.sqlite3` to keep a local record of each run.
