# validate_mcp stdout failure contract

`scripts/validate_mcp.py` writes machine-readable output to stdout for `--check`
results, `--merge` JSON, and usage text. A closed or unwritable stdout pipe must
not turn a completed operation into an `Exception ignored` traceback or exit
status 120.

When a stdout write or flush raises `OSError`, the script:

1. Writes `error: cannot write <what>: <error>` to stderr, where `<what>` is
   `MCP validation result`, `merged MCP configuration`, or `usage text`.
2. Points stdout at the null device so interpreter shutdown cannot raise a
   second `BrokenPipeError`.
3. Exits with status 1.

`--merge` performs the config write before printing the merged JSON, and writes
`Written to: <path>` to stderr before the stdout write. If stdout then fails,
the config remains written and the stderr diagnostic records both the write
and the stdout failure. Existing backup and `WARNING` behavior is unchanged.
