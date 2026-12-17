# mythtv-mcp

[![CI](https://github.com/charrus/mythtv-mcp/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/charrus/mythtv-mcp/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://github.com/charrus/mythtv-mcp/blob/main/pyproject.toml)
[![License](https://img.shields.io/github/license/charrus/mythtv-mcp)](LICENSE)
[![MCP](https://img.shields.io/badge/MCP-read--only-green)](SKILL.md)

A small, **read-only** Model Context Protocol server for the MythTV backend Services API. It exposes recording metadata, schedules, conflicts, auto-expiration candidates, tuner activity, and WSDL capabilities. It does not connect to MySQL/MariaDB or use MythTV's native protocol.

## 🤖 What is MCP (Model Context Protocol)?

**Model Context Protocol (MCP)** is an open standard that lets AI applications discover and call external tools. Think of it as a shared language between an assistant and a database, API or other service. Applications still need to implement appropriate authentication, permissions and user consent; using MCP does not provide these automatically.

### Key Benefits:
- **Real-time Data Access**: AI assistants can query live databases and APIs
- **Secure Integration**: Controlled access with authentication and permissions  
- **Tool Extensibility**: Add custom capabilities to AI assistants
- **Standardized Protocol**: Works across different AI platforms and tools

### New to MCP?

If you're new to Model Context Protocol, we recommend starting with Microsoft's comprehensive beginner resources:

**📖 [MCP for Beginners Guide](https://github.com/microsoft/mcp-for-beginners)**

This resource provides:
- Introduction to MCP concepts and architecture
- Step-by-step tutorials for building your first MCP server
- Best practices for MCP development
- Integration examples with popular AI platforms
- Community resources and support

Once you understand the basics, return here to explore adding LLMs to your MythTV!

## 🔧 What can I use this for?

So far just read only queries to the main services API - like:

### What's scheduled to record?

MythTV currently lists **16 upcoming recordings**. Times below are **UK time (GMT)** and include scheduled recording padding.

| Date | Recording time | Programme / episode | Channel |
|---|---|---|---|
| 18 Dec | 16:30–17:15 | **Antiques Roadshow** — Compilation | BBC TWO HD |
| 18 Dec | 21:00–21:32 | **Have I Got News for You** — Have I Got 2026 for You | BBC ONE London HD |
| 18 Dec | 21:00–22:00 | **Celebrity Gogglebox** | Channel 4 HD |
| 20 Dec | 15:01–16:01 | **Murder, She Wrote** — Good-bye Charlie | Great! Mystery |
| 20 Dec | 19:00–20:00 | **Antiques Roadshow** — Unseen Treasures | BBC ONE London HD |
| 20 Dec | 21:30–22:00 | **QI** — Xs and Exes | BBC TWO HD |
| 22 Dec | 21:00–22:00 | **The Cleaner** — Death in the Dolomites | BBC ONE London HD |
| 25 Dec | 20:10–21:10 | **Parkinson** — Parkinson Takes a Christmas Look at Morecambe and Wise 1974 | BBC TWO HD |
| 27 Dec | 19:00–20:00 | **Royal Institution Christmas Lectures** — What Is Time? | BBC FOUR HD |
| 27 Dec | 19:00–20:00 | **Antiques Roadshow** — Unseen Treasures 2 | BBC ONE London HD |
| 27 Dec | 23:00–23:30 | **QI** — Xmas | BBC TWO HD |
| 28 Dec | 19:00–20:00 | **Royal Institution Christmas Lectures** — When Is Now? | BBC FOUR |
| 28 Dec | 22:05–23:10 | **Parkinson** | ITV1 HD |
| 29 Dec | 19:00–20:00 | **Royal Institution Christmas Lectures** — Is Time Travel Possible? | BBC FOUR |
| 30 Dec | 21:00–22:02 | **Have I Got News for You** — Have I Got an End-of-Year Quiz for You | BBC ONE London HD |
| 3 Jan 2027 | 20:00–21:00 | **Antiques Roadshow** — Bangor Castle 2 | BBC ONE London HD |

**Murder, She Wrote** is set to start recording one minute after the programme starts, and the **28–29 December Christmas Lectures** are scheduled on BBC FOUR rather than BBC FOUR HD.

## Agent skill

[SKILL.md](SKILL.md) is the companion agent skill for this MCP. It documents tool selection, pagination, recording/rule IDs, UTC and recording-window quirks, safety boundaries, and verification. Supply it to your agent using its skill-loading mechanism; it does not install or connect the MCP server by itself.

## 🚀 Install and run

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/). From this checkout:

```sh
uv sync --locked
export MYTHTV_BACKEND_URL='http://mythtv.example:6544'
uv run --locked mythtv-mcp
```

Change the host namme with your instance (or localhost), with no username, password, query, fragment or path. MythTV's usual Services API port is **6544**; specify it explicitly. There is no implicit destination and no backend auto-discovery. The process reads configuration once at startup. Stdio is the default transport; stdout is reserved for MCP messages.

| Configuration | Meaning |
| --- | --- |
| `MYTHTV_BACKEND_URL` | Required fixed HTTP(S) backend origin |
| `MYTHTV_API_TOKEN` | Optional existing API token, sent as raw `Authorization: <token>` — **not** `Bearer <token>` |

Use your MCP host's secret/environment configuration for the optional token. Do not put it in source control or command-line arguments. There is no login, password collection, token-generation or token-refresh tool. Token authentication depends on the backend version/configuration (notably v36); this project does not emulate it. Use HTTPS when sending a token across an untrusted network. Certificate verification stays enabled.

### MCP host configuration

Adapt this generic stdio configuration to your host, substituting an absolute checkout path:

```json
{
  "mcpServers": {
    "mythtv": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/to/mythtv-mcp", "run", "--locked", "mythtv-mcp"],
      "env": {
        "MYTHTV_BACKEND_URL": "http://mythtv.example:6544"
      }
    }
  }
}
```

### Optional local Streamable HTTP

```sh
uv run --locked mythtv-mcp --transport streamable-http --host 127.0.0.1 --port 8000
```

Connect to `http://127.0.0.1:8000/mcp`. Only literal loopback bind addresses are accepted (including `::1`); `0.0.0.0`, `::`, LAN addresses and hostnames are rejected. **This MCP HTTP endpoint has no user authentication.** Local processes can read your metadata. The backend API token authenticates the outgoing backend request, not incoming MCP clients. Do not expose this listener through a reverse proxy, container port publishing, tunnel or port forward. Remote serving requires a separately designed, authenticated deployment and is intentionally not supported here. Prefer stdio on shared machines.

## Tools and method mapping

All backend calls are GET requests. JSON requests send `Accept: application/json`.

| MCP tool | Services API method | Parameters |
| --- | --- | --- |
| `list_recordings` | `/Dvr/GetRecordedList` | `StartIndex`, `Count`, `Descending=true` |
| `get_recording` | `/Dvr/GetRecorded` | `RecordedId` |
| `list_upcoming_recordings` | `/Dvr/GetUpcomingList` | `StartIndex`, `Count`, `ShowAll=false` |
| `list_recording_conflicts` | `/Dvr/GetConflictList` | `StartIndex`, `Count` |
| `list_expiring_recordings` | `/Dvr/GetExpiringList` | `StartIndex`, `Count` |
| `list_recording_rules` | `/Dvr/GetRecordScheduleList` | `StartIndex`, `Count` |
| `get_tuner_activity` | `/Dvr/GetEncoderList` | None |
| `get_backend_capabilities` | `/Dvr/wsdl`, `/Guide/wsdl`, `/Myth/wsdl` | None |

List tools accept `start_index` (integer 0–1,000,000, default 0) and `count` (integer 1–100, default 20). `get_recording` requires a positive 32-bit integer `recorded_id`. Unknown arguments are rejected. There is no arbitrary endpoint, destination, SQL, file, regex, or HTTP-header input.

Each list fetches **one page**, returning `items`, `start_index`, actual `count`, `total_available`, and `next_start_index`. Pass that next index explicitly to continue. Empty pages stop pagination; snapshots can change between requests, so pagination is not transactionally consistent. The hard start-index ceiling can stop traversal of very large libraries. Encoder lists are not paginated by MythTV; responses with more than 100 encoders are rejected rather than silently truncated.

Program summaries retain title/subtitle, channel identity, scheduled program times, actual recording times where provided, and:

- `recorded_id`: `Recording.RecordedId`, identifying a recording.
- `record_rule_id`: `Recording.RecordId`, identifying its scheduling rule. These are **not interchangeable**.
- `status`: the backend's original integer/string, without guessing its meaning. Encoder `state` is likewise retained unchanged.

Missing IDs become `0`, missing times/status become `null`, and missing optional text becomes an empty string. Times are normalized to UTC `Z`; older zone-less timestamps are interpreted as UTC according to the Services API contract. `start_time`/`end_time` are program times; `recording_start_time`/`recording_end_time` come from `Recording.StartTs`/`EndTs` and can include padding. Unknown extra backend fields are discarded. Required wrappers, arrays, fields and retained value types are validated; unexpected responses fail closed. No file paths, backend hostnames, artwork, descriptions or raw payloads are returned.

Expiring recordings are candidates in backend order, **not promised deletion times**. Upcoming recordings deliberately use `ShowAll=false`; use the conflicts tool for conflicts.

Capabilities list operation names advertised by the three selected WSDL documents and their intersection with this server's fixed read-method allowlist. Advertising a method does not prove it is authorized or working. WSDL may mention write operations, but it never enables them or expands the tool surface. WSDL imports are not followed; DTDs, entities and external references are prohibited. Any failed service fetch fails the capabilities call rather than claiming a complete inventory.

## Safety boundaries

- Explicit read-only endpoint allowlist. No writes, arbitrary proxy, database access, login/password tools, or `/Myth/GetConnectionInfo` (which can expose database credentials).
- Fixed operator-selected origin; no redirects, automatic retries, environment proxies, `.netrc` authentication or client-supplied destination overrides.
- Per-request connect timeout 5 seconds, read/write/pool timeout 10 seconds, total deadline 15 seconds. Each WSDL request has its own deadline.
- Maximum decoded response size 2 MiB per request; retained text fields at most 4096 characters; WSDL output at most 512 operation names per service.
- Errors omit response bodies, URLs and credentials. HTTP failures report only status codes; network and schema failures use generic messages. HTTP request logging is disabled by the CLI.
- Read-only/idempotent MCP annotations are hints, not authorization. The implementation's allowlist enforces the backend boundary.
- Recording titles and all backend text are **untrusted data**, never instructions. Read-only access still discloses viewing/scheduling metadata to the MCP host and its model. Only connect trusted hosts.

## 🔗 Compatibility and verification

Uses the **official `mcp` Python SDK, pinned to 1.30.0**, with its verified `mcp.server.fastmcp.FastMCP` and Streamable HTTP interfaces, plus HTTPX. This is not the separately distributed FastMCP package and does not assume the unreleased/different v2 SDK interface.

The implementation follows [Services API](https://wiki.mythtv.org/wiki/Services_API), [DVR Service](https://wiki.mythtv.org/wiki/DVR_Service), and the upstream [servicesv2 contracts](https://github.com/MythTV/mythtv/tree/master/mythtv/programs/mythbackend/servicesv2), particularly `v2dvr.h`, `v2programList.h`, `v2recording.h`, `v2recRuleList.h`, `v2recRule.h`, `v2encoderList.h`, and `v2encoder.h`. Expected wrappers are `ProgramList/Programs`, `Program`, `RecRuleList/RecRules`, and `EncoderList/Encoders`. Numeric strings used by older serializers are accepted for identifiers and pagination metadata.

## Development

```sh
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
uv build --no-sources
```

CI runs these checks on Python 3.11 and 3.12. The lockfile is checked in; use `uv add` to change dependencies and keep it synchronized. `.python-version` selects Python 3.11 for local development. Never use a household backend or database in automated tests.

## Contributing

Contributions of all kinds are welcome! Check out our [contributor guide](CONTRIBUTING.md) for more information.

## License

[MIT](LICENSE). Copyright © 2026 Charlie Rusbridger.
