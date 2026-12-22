# x402-manifest-compat-auditor

Catch the silent zero-endpoint extraction **before** a directory
submission wastes a day.

x402 services publish a discovery manifest (usually at
`/.well-known/x402`) listing their paid endpoints. Directories, indexes
and marketplaces fetch that manifest and extract the endpoint URLs.
Two failure modes in that pipeline are silent — nothing errors, the
listing just never happens:

1. **Manifest shape drift (v1 `url` vs v2 `resource`).** x402 v1
   manifests key each resource's endpoint URL as `url`; v2 manifests
   key it as `resource`. A reader that only looks for one key extracts
   **0 endpoints** from a manifest written in the other shape. In
   production this hid an entire rail's 209 endpoints: every submission
   run reported "0 to submit" and looked complete.
2. **Truncated parameterized routes.** A manifest generator that cuts
   a route template at its first path parameter declares
   `https://host/chain/block/:` instead of
   `https://host/chain/block/:blockNumber`. Directories that validate
   route templates reject the truncated declaration, so every
   parameterized route stays unindexed while the static routes list
   fine — a partial gap that is easy to miss in a count of hundreds.

## What it does

`manifest-audit.py` fetches one or more manifests and, for each:

- extracts endpoint URLs under **both** shapes and reports the split
  (`v1 'url': N, v2 'resource': M`),
- **fails loudly** (nonzero exit, clear message) when a manifest
  extracts 0 endpoints,
- flags any declared URL that appears truncated at its first path
  parameter (empty parameter name — path ends with `:` or `/:`, or a
  `:` immediately followed by `/`), and, when an entry also carries its
  full template in a `path`/`route` field, any declared URL whose path
  doesn't match that template.

Manifests are fetched with `curl`, not urllib: some egress proxies
truncate large chunked responses read through urllib (`IncompleteRead`
on ~0.3–1 MB manifests) while curl streams them intact. One retry on a
failed read. Local file paths work too, which is how the fixtures run.

## Usage

```bash
python3 manifest-audit.py https://api.example.com/.well-known/x402
python3 manifest-audit.py --config config.json     # {"manifests": [...]}
python3 manifest-audit.py fixtures/manifest-v2.json
python3 manifest-audit.py --allow-truncated <url>  # truncated = warning only
```

Exit code is 0 only when every manifest extracted endpoints and no
truncated routes were found — safe to gate a submission pipeline on.

## Self-test

```bash
python3 test_manifest_audit.py
```

Runs the extractor and the CLI against `fixtures/`: a v1 manifest, a
v2 manifest, a truncated-route manifest, and an empty manifest (the
zero-extraction failure).

## Limits

- The truncation check is a heuristic. It catches empty/cut parameter
  names and declared-vs-template mismatches; a generator that drops the
  whole `:param` tail *and* the trailing slash, leaving a clean-looking
  static path, cannot be detected from the manifest alone — compare
  against your server's route table for that case.
- It audits the manifest document only. It does not call the endpoints,
  verify 402 challenges, or submit anything anywhere.
- Manifests are expected to carry a top-level `resources` list, per
  the x402 discovery format.

---
<!-- manteclaw-funnel -->
**More from Manteclaw:** free MCP server with 100 tools (no API key) — add `https://manteclaw-mcp-lite.fly.dev/mcp` to your MCP client. Paid per-call x402 APIs (signed receipts, five chains): https://manteclaw-x402.fly.dev/ · Offline dev-tool bundles: [Signatures, Hashes & Encoding Toolkit](https://payhip.com/b/jqvT4) and more at https://payhip.com/Manteclaw
