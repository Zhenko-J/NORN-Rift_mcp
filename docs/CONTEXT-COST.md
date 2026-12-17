# What the tool list costs, and how to make it smaller

An MCP client receives the list of tools before your first question. With every tool listed, that is a large part of a context window. Some clients load tool descriptions only when needed and pay much less; the figures below are what RIFT sends.

Measured on 2026-12-17 with `rift-mcp tools --weight` (bytes of `tools/list`, compact JSON). Tokens are an estimate at 3.5 to 4 bytes per token, not a tokenizer count.

| Started with | Tools | Bytes | Tokens (estimate) |
|---|---:|---:|---:|
| `serve` (default: every tool) | 345 | 406,072 | 102k to 116k |
| `serve --profile structure` | 149 | 178,324 | 45k to 51k |
| `serve --profile document` | 157 | 172,226 | 43k to 49k |
| `serve --profile model` | 141 | 164,664 | 41k to 47k |
| `serve --profile mep` | 111 | 120,278 | 30k to 34k |
| `serve --profile read` | 113 | 107,982 | 27k to 31k |
| `serve --profile autocad` | 72 | 71,680 | 18k to 20k |
| `serve --toolsets-on-demand` | 46 | 44,340 | 11k to 13k |

## How to choose

- **Your client loads tool descriptions on demand**: keep the default.
- **One kind of work**: the profile of that work. What each one holds: [serve profiles](REFERENCE.md#serve-profiles).
- **Audit, questions, no change**: `--profile read`. It serves no write tool and no free code (`run_query` included).
- **The smallest start**: `--toolsets-on-demand`. The assistant switches toolsets on with `enable_toolsets`; this needs a client that reads the tool list again when it changes.

Put the option in the server's arguments in your client's configuration, for example `"args": ["serve", "--profile", "document"]`.

## During a session

- `read_many` runs up to ten reads in one call.
- Long lists answer one page at a time (`next_offset`); ask for the fields you need.

The current figures: `uv run --directory server rift-mcp tools --weight`. A test (`test_weight.py`) holds the whole list, the core and each tool under a ceiling (ADR-055).
