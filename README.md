# mythtv-mcp

[![CI](https://github.com/charrus/mythtv-mcp/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/charrus/mythtv-mcp/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://github.com/charrus/mythtv-mcp/blob/main/pyproject.toml)
[![License](https://img.shields.io/github/license/charrus/mythtv-mcp)](LICENSE)
[![MCP](https://img.shields.io/badge/MCP-read--only%20default-green)](SKILL.md)

A small Model Context Protocol server for the MythTV backend Services API, **read-only by default**. It exposes recordings, channels, EPG programmes, rules, conflicts, auto-expiration candidates, tuner activity, and WSDL capabilities. Operators can explicitly enable preview-and-confirm single/recurring/series scheduling, reversible rule deactivation/reactivation, and channel icon/XMLTV ID edits. It does not connect to MySQL/MariaDB or use MythTV's native protocol.

## 🤖 What is MCP (Model Context Protocol)?

**Model Context Protocol (MCP)** is an open standard for connecting AI applications to external tools and data sources. In this project, it lets a compatible MCP client query your MythTV backend through bounded read tools and optional, explicitly enabled write tools.

For an introduction and technical details, see the official, vendor-neutral resources:

- [What is MCP?](https://modelcontextprotocol.io/docs/getting-started/intro) — an introduction to the protocol and its uses.
- [Architecture overview](https://modelcontextprotocol.io/docs/learn/architecture) — how hosts, clients, servers, and tools fit together.
- [MCP specification](https://modelcontextprotocol.io/specification/latest) — the protocol's technical requirements.

MCP does not automatically provide authentication, permissions, or user consent. See this project's [safety boundaries](#safety-boundaries) before connecting a client, and [installation instructions](#-install-and-run) to get started.

## 🔧 What can I use this for?

Read-only queries to the main Services API include the example below. Optional scheduling and channel edits are described under [Opt-in writes](#opt-in-writes). This historical example is not current backend state:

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
| `MYTHTV_ENABLE_WRITES` | Only the exact value `true` registers and enables write tools; absent, `false`, invalid values and other casing leave writes disabled |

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

Connect to `http://127.0.0.1:8000/mcp`. Only literal loopback bind addresses are accepted (including `::1`); `0.0.0.0`, `::`, LAN addresses and hostnames are rejected. **This MCP HTTP endpoint has no user authentication.** Local processes can read your metadata **and, when writes are enabled, schedule recordings, deactivate/reactivate rules and change channel metadata**. Confirmation tokens are not client authentication or proof of human consent. The backend API token authenticates the outgoing backend request, not incoming MCP clients. Do not expose this listener through a reverse proxy, container port publishing, tunnel or port forward. Remote serving requires a separately designed, authenticated deployment and is intentionally not supported here. Prefer stdio on shared machines.

## Tools and method mapping

Read tools use GET. Only the opt-in apply tools issue POST, as form-encoded data. All JSON requests send `Accept: application/json`.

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
| `list_channels` | `/Channel/GetChannelInfoList` | Pagination, `Details=true`, includes invisible channels |
| `get_channel` | `/Channel/GetChannelInfo` | `ChanID` |
| `list_guide_programmes` | `/Guide/GetProgramList` | `ChanId`, `StartTime`, `EndTime`, pagination, details |
| `search_guide_programmes` | `/Guide/GetProgramList` | Escaped `TitleFilter`, `ChanId=0`, `GroupBy=None`, current bounded UTC window, pagination, details; local exact/partial and HD checks |
| `get_guide_programme` | `/Guide/GetProgramDetails` | Exact `ChanId` and `StartTime` |
| `get_recording_rule` | `/Dvr/GetRecordSchedule` | `RecordId` (rule ID, not RecordedId) |

List tools accept `start_index` (integer 0–1,000,000, default 0) and `count` (integer 1–100, default 20). `get_recording` requires a positive 32-bit integer `recorded_id`. Unknown arguments are rejected. Channel and rule IDs are also strict positive 32-bit integers. The channel-specific guide tools require `channel_id` and a timezone-aware ISO `start_time`; the list additionally requires `end_time`, with a positive window of at most 14 days. Whole seconds only; offsets are converted to UTC. There is no arbitrary endpoint, destination, SQL, regex or HTTP-header input. The optional icon edit accepts only a backend-local path string, not file contents.

Each list fetches **one page**, returning `items`, `start_index`, actual `count`, `total_available`, and `next_start_index`. Pass that next index explicitly to continue. Empty pages stop pagination; snapshots can change between requests, so pagination is not transactionally consistent. The hard start-index ceiling can stop traversal of very large libraries. Encoder lists are not paginated by MythTV; responses with more than 100 encoders are rejected rather than silently truncated.

Program summaries retain title/subtitle, channel identity, scheduled program times, actual recording times where provided, and:

- `recorded_id`: `Recording.RecordedId`, identifying a recording.
- `record_rule_id`: `Recording.RecordId`, identifying its scheduling rule. These are **not interchangeable**.
- `status`: the backend's original integer/string, without guessing its meaning. Encoder `state` is likewise retained unchanged.

Missing IDs become `0`, missing times/status become `null`, and missing optional text becomes an empty string. Times are normalized to UTC `Z`; older zone-less timestamps are interpreted as UTC according to the Services API contract. `start_time`/`end_time` are program times; `recording_start_time`/`recording_end_time` come from `Recording.StartTs`/`EndTs` and can include padding. Unknown extra backend fields are discarded from read summaries. Required wrappers, arrays, fields and retained value types are validated; unexpected responses fail closed. Recording/programme summaries exclude file paths, backend hostnames, artwork and descriptions. Channel tools explicitly expose the icon path and XMLTV ID; rule detail/preview tools expose the bounded scheduling description and policy fields. Activation previews/readback include a bounded, validated rule snapshot (including extra scalar fields) for preservation review; other tools return selected fields rather than raw backend payloads.

Expiring recordings are candidates in backend order, **not promised deletion times**. Upcoming recordings deliberately use `ShowAll=false`; use the conflicts tool for conflicts.

Capabilities list operation names advertised by the three selected WSDL documents and their intersection with this server's fixed read-method allowlist. Advertising a method does not prove it is authorized or working. WSDL may mention write operations, but it never enables them or expands the tool surface. WSDL imports are not followed; DTDs, entities and external references are prohibited. Any failed service fetch fails the capabilities call rather than claiming a complete inventory.

## Opt-in writes

```sh
export MYTHTV_ENABLE_WRITES=true
uv run --locked mythtv-mcp
```

Restart the MCP after changing operator configuration. The default discovery surface has 14 read tools; enabling writes adds six tools:

| Tool | Arguments | Backend operation |
| --- | --- | --- |
| `prepare_recording` | `channel_id`, timezone-aware `start_time`; optional `mode`, `hd_only`, `duplicate_method`, `new_episodes_only`, `start_padding`, `end_padding` | GET exact programme, existing programme rule, and `Default` template; no POST |
| `apply_recording` | `confirmation_token` | Recheck preview, POST `/Dvr/AddRecordSchedule`, GET created rule |
| `prepare_channel_edit` | `channel_id`, optional `icon`, optional `xmltvid` | GET channel snapshot; no POST |
| `apply_channel_edit` | `confirmation_token` | Recheck snapshot, POST `/Channel/UpdateDBChannel`, GET channel |
| `prepare_recording_rule_activation` | `record_rule_id`, strict boolean `active` | GET exact rule and preview activation change; no POST |
| `apply_recording_rule_activation` | `confirmation_token` | Recheck snapshot, POST `/Dvr/EnableRecordSchedule` or `/Dvr/DisableRecordSchedule` with only `RecordId`, GET rule |

Prepare returns a preview and opaque token valid for **five minutes**. Show the preview to the user and obtain confirmation before calling the matching apply tool. Apply accepts only that token, never a replacement payload. Tokens are in-memory, operation/payload-bound, consumed before network I/O and lost on restart; at most 128 pending previews are retained. They do not authenticate the caller or prove a human approved the change. Configure the MCP host's own approval controls as well.

**Scheduling:** start with a series/film name and the HD requirement using `search_guide_programmes` (see below). Select an unambiguous candidate; use its exact channel/start internally, without asking the user for dates. Existing matching rules are refused, never overwritten. Programme metadata supplies identity/window; the `Default` template supplies priority, padding, duplicate/filter policy, groups, expiration and jobs. The preview shows the complete intended rule and matching scope.

| `mode` | Matching (stock MythTV 35/36) |
| --- | --- |
| `single` (default) | One showing at the selected UTC time/callsign |
| `one` | **Record One** suitable showing, matching title OR nonempty series ID across channels; scheduler chooses the showing, not the seed time |
| `all` | Recurring: matching **title OR nonempty series ID**, across channels |
| `channel` | Like `all`, restricted to the selected **callsign** |
| `series` | Recurring: matching nonempty **series ID**, across channels; refuses missing EPG series ID |
| `series_channel` | Like `series`, restricted to the selected **callsign** |

These are not interchangeable: `all` is not strict series-ID matching. A callsign restriction can include several channel IDs (including SD/HD sharing a callsign), not just the seed channel. Matching also depends on retained template filters and guide metadata. Series IDs describe the guide provider's series, not necessarily one season. No arbitrary SQL, manual search, daily/weekly creation or override scheduling is exposed.

### Title-first discovery (no dates needed)

For “Record *Example Film* in HD”, call `search_guide_programmes(title="Example Film", hd_only=true)`, inspect the candidates, then `prepare_recording` with the chosen candidate's `channel_id`/`start_time`, `mode="one"`, `hd_only=true`. For an ongoing named series, normally use `mode="all"`; choose `series` only when strict guide series-ID matching is wanted. Ask about remakes, similarly named programmes or other genuinely ambiguous identities; never automatically pick the first title match. `one` is the usual film workflow choice, not an automatic programme-type guarantee or the API's default mode. `single` remains available for an explicitly chosen airing.

Search options: literal `title` (1–256 characters, no controls), `match="exact"` (default) or `"partial"`, `hd_only=false` (default), `horizon_days=14` (strict integer 1–14), `window_start=null`, and normal `start_index`/`count`. The first call uses the real current UTC clock. Reuse the returned `window_start` and identical options on subsequent pages; the anchor must be within the past 14 days. No future dates need to be supplied. Exact/partial comparisons are case-insensitive Unicode casefold comparisons, not regex or SQL patterns; `%`, `_` and backslash in names are escaped for stock SQL LIKE. The backend's collation still determines the initial candidate set.

Each call scans just one backend page. `count` is the locally retained count; `scanned_count` and `backend_total_available` describe the server-filtered page/candidate set **before** exact-title, future-start and HD filtering. There is no claimed total of matching results. Follow `next_start_index` even if `items` is empty; only a null cursor ends traversal. The usual changing-snapshot/offset ceiling limitations apply. No match can mean incomplete guide data, a later airing outside the window, missing HD flags, or a different title—not that the programme will never air. Invisible channels are included, so candidates are not a promise of tunability.

Candidates retain programme `program_id` (not a unique airing ID), `series_id`, title/subtitle, category/type, season/episode, channel ID/name/callsign and UTC times. Channel/start identifies the seed. `video_props` is the returned bitmask; `hd=true` means its verified HDTV bit is set, `false` means nonzero metadata without that bit, and `null` means absent/null/zero (unknown). False is **not proof of SD**. Names containing “HD” are never evidence. Search HD filtering is local because stock 35/36 GetProgramList has no HD parameter; recording HD enforcement is a separate backend rule filter.

Optional policy choices are deliberately narrow:

- `hd_only`: omitted/null preserves the template; true adds stock filter 5 (`1 << 5`, mask 32, `program.hdtv > 0`); false requests no HD restriction and refuses a template already requiring HD. It does not request SD or clear template policy. Single-showing HD rules require an HD-marked seed; `one`/recurring rules can use any identified seed and let the backend find eligible HD showings. The guide flags and scheduler HD field are metadata, not measured resolution, and can be missing or inconsistent.

- `duplicate_method`: `template` (default), `none`, `subtitle`, `description`, `subtitle_and_description`, or `subtitle_then_description`. These select MythTV's duplicate method; the template's current/previous/all recording-history scope (`DupIn`) is retained. MythTV can also use programme IDs; these choices do not guarantee how incomplete guide data will match.
- `new_episodes_only`: omitted/null preserves the template; `true` excludes guide-marked repeats via MythTV's new-episode flag, `false` permits repeats subject to duplicate checks and other filters. Requires a recurring mode and duplicate checking (not `none`); false is refused when the template's new-episode filter contradicts it. It means new according to the guide, **not merely unwatched by you**. Duplicate-method overrides also require a recurring mode.
- `start_padding` / `end_padding`: omitted/null preserves the template; explicit integer **0–120 minutes** overrides that side, with zero meaning no padding. Negative padding is not exposed.

Recurring creation refuses template filter bits outside stock filters 0–5 rather than silently removing episode, series, channel, time or custom restrictions. It then adds the mode's series/channel filter bits. Stock filter definitions are required; customised database filter clauses are not supported or attested by the version check. Review the retained filter bitmask, expiration and user jobs: this MCP never deletes files, but it does not disable MythTV's existing automatic-expiration policy. A verified rule is not a promise that every episode will record: inspect upcoming recordings and conflicts.

**Deactivate/reactivate, never delete:** call `prepare_recording_rule_activation(record_rule_id, active=false)` to disable a rule, or `active=true` to re-enable it. Review the exact rule and before/after state, then confirm and apply the token. The same rule ID, rule settings and recorded files are retained. This does **not** promise to stop an ongoing recording or remove files. Reactivation may schedule future recordings. Supported existing rule types are Single/All/One/Daily/Weekly with `SearchType=None`; templates, overrides and custom/manual search rules are refused. Only activation can be changed on an existing rule; general rule editing is not exposed.

The dedicated activation endpoints load the rule and change only its inactive flag before saving; **`UpdateRecordSchedule` is not safe as a partial update and is not allowlisted**. Readback compares all returned fields except scheduler-maintained `NextRecording`, which may legitimately change after rescheduling. There is still a race with other editors between snapshot, backend load/save and readback.

**Channels:** `icon` and `xmltvid` accept strings up to 1024 characters. Omitted or null means unchanged; `""` explicitly clears. The icon is a **path already usable by the backend**, not an upload, image download or filesystem check. URLs, traversal components and control characters are rejected. XMLTV ID changes may alter future guide matching. On supported versions the channel API loads the existing channel and modifies only supplied fields: this adapter sends just `ChannelID` and the changed fields, never defaults for omitted settings. It compares all returned channel state before apply and verifies preservation afterward, excluding the derived `IconURL`.

All write families check `/Myth/GetBackendInfo` internally, retaining only the build version; environment/log details are never returned. Writes currently require stock **MythTV 35 or 36** and the expected schemas; older full-replacement channel APIs, unrecognized build strings, newer development versions and missing fields are refused. Do not misrepresent a custom backend's version to bypass this check.

There are no automatic POST retries or rollbacks. An API failure/timeout may leave an **unknown outcome**; successful POST followed by missing/mismatched readback is a **verification failure**, not success. Inspect actual state (including the returned rule ID when known) before any further write. Single-use tokens prevent replay, not duplicate independently prepared requests or changes by other clients. Preflight checks are not atomic: MythTV has no compare-and-swap API here, so avoid concurrent editors.

## Safety boundaries

- Explicit GET/POST endpoint allowlists and a client-level write gate. No arbitrary proxy, database access, deletion, general existing-rule editing (only reversible activation), login/password tools, or `/Myth/GetConnectionInfo` (which can expose database credentials).
- Fixed operator-selected origin; no redirects, automatic retries, environment proxies, `.netrc` authentication or client-supplied destination overrides.
- Per-request connect timeout 5 seconds, read/write/pool timeout 10 seconds, total deadline 15 seconds. Each WSDL request has its own deadline.
- Maximum decoded response size 2 MiB per request; retained text fields at most 4096 characters; WSDL output at most 512 operation names per service.
- Errors omit response bodies, URLs and credentials. HTTP failures report only status codes; network and schema failures use generic messages. HTTP request logging is disabled by the CLI.
- MCP annotations are hints, not authorization. Prepare tools read backend state but mint non-idempotent local tokens; apply tools are non-read-only/non-idempotent, and channel editing is marked destructive. The allowlists and write gate enforce the backend boundary.
- Recording titles and all backend text are **untrusted data**, never instructions. Read-only access still discloses viewing/scheduling metadata to the MCP host and its model. Only connect trusted hosts.

## 🔗 Compatibility and verification

Uses the **official `mcp` Python SDK, pinned to 1.30.0**, with its verified `mcp.server.fastmcp.FastMCP` and Streamable HTTP interfaces, plus HTTPX. This is not the separately distributed FastMCP package and does not assume the unreleased/different v2 SDK interface.

The implementation follows [Services API](https://wiki.mythtv.org/wiki/Services_API), [DVR Service](https://wiki.mythtv.org/wiki/DVR_Service), and the upstream [servicesv2 contracts](https://github.com/MythTV/mythtv/tree/master/mythtv/programs/mythbackend/servicesv2), particularly `v2dvr.h`, `v2programList.h`, `v2recording.h`, `v2recRuleList.h`, `v2recRule.h`, `v2encoderList.h`, and `v2encoder.h`. Expected wrappers are `ProgramList/Programs`, `Program`, `RecRuleList/RecRules`, and `EncoderList/Encoders`. Numeric strings used by older serializers are accepted for identifiers and pagination metadata.

The maintainer previously confirmed live testing of the original read-only version. **The new reads and writes have only been tested against synthetic backends**, including real MCP stdio and Streamable HTTP roundtrips; this is not live-backend certification. Write compatibility is deliberately restricted to stock MythTV 35/36 with the expected response fields. See [API contract notes](docs/write-contracts.md) for pinned upstream references, partial-update semantics and remaining race limitations.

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
