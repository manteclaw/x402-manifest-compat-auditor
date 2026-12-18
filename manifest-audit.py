#!/usr/bin/env python3
"""Audit x402 discovery manifests for silent extraction failures.

x402 services publish a discovery manifest (usually at
``/.well-known/x402``) listing their paid endpoints. Directories and
indexes fetch that manifest and extract the endpoint URLs. Two failure
modes are *silent* — the submission "works", it just lists nothing (or
lists a route the directory then rejects):

1. **Manifest shape drift.** x402 v1 manifests key each resource's
   endpoint URL as ``url``; v2 manifests key it as ``resource``. A
   reader that only looks for one key extracts **0 endpoints** from a
   manifest written in the other shape — no error, just an empty list.
   (In production this hid 209 endpoints for a day.)

2. **Truncated parameterized routes.** A manifest generator that cuts
   a route template at its first path parameter declares
   ``https://host/chain/block/:`` (or drops the template tail entirely)
   instead of ``https://host/chain/block/:blockNumber``. Directories
   that validate a route template reject the truncated declaration, so
   the parameterized routes never get indexed while the static ones
   list fine.

This auditor fetches one or more manifests, extracts endpoints under
BOTH shapes, reports the per-shape counts, fails loudly (nonzero exit)
when a manifest extracts 0 endpoints, and flags truncated routes.

Fetching uses ``curl`` rather than urllib: some egress proxies truncate
large chunked responses read through urllib (``IncompleteRead`` on
~0.3–1 MB manifests), while curl streams them intact. One retry on a
failed/truncated read. Local file paths and ``file://`` URLs are read
directly, which is how the bundled fixtures and self-test work.

Usage:
    python3 manifest-audit.py https://api.example.com/.well-known/x402
    python3 manifest-audit.py --config config.json
    python3 manifest-audit.py fixtures/manifest-v2.json

Exit codes: 0 = every manifest extracted endpoints and no truncated
routes were found; 1 = at least one manifest failed (fetch error, parse
error, 0 endpoints, or truncated routes — unless --allow-truncated).
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit


def fetch_manifest(source):
    """Return the parsed manifest dict for a URL or local path.

    Remote manifests are fetched with curl (see module docstring) with
    one retry; local paths are read from disk.
    """
    if source.startswith(("http://", "https://")):
        last_err = None
        for _ in range(2):
            proc = subprocess.run(
                ["curl", "-s", "--max-time", "60", source],
                capture_output=True, text=True, timeout=90,
            )
            try:
                return json.loads(proc.stdout)
            except Exception as exc:  # truncated body, non-JSON, ...
                last_err = exc
        raise last_err
    path = Path(source[len("file://"):] if source.startswith("file://") else source)
    return json.loads(path.read_text())


def _is_truncated(url, entry):
    """Heuristic: does this declared URL look cut at a path parameter?

    Flags a URL when:
    - its path contains a ``:`` parameter marker whose name is empty or
      cut off (path ends with ``:`` or ``/:``, or a ``:`` is immediately
      followed by ``/`` or end-of-path), or
    - the manifest entry also carries the full route template in a
      ``path``/``route`` field and the declared URL's path does not
      equal that template.
    """
    path = urlsplit(url).path
    if ":" in path:
        # A ':' immediately followed by '/' or end-of-path means the
        # parameter name was cut off (or never written) => truncated.
        idx = path.find(":")
        while idx != -1:
            nxt = path[idx + 1] if idx + 1 < len(path) else ""
            if nxt == "" or nxt == "/":
                return True
            idx = path.find(":", idx + 1)
    template = entry.get("path") or entry.get("route")
    if template and ":" in template and path != template:
        return True
    return False


def extract_endpoints(manifest):
    """Extract endpoint URLs from a manifest dict under both shapes.

    Returns (urls, v1_count, v2_count, truncated_urls). An entry keyed
    ``url`` counts as v1; an entry keyed ``resource`` counts as v2. An
    entry carrying both counts once, as v1 (the v1 key wins, mirroring
    ``res.get("url") or res.get("resource")``).
    """
    urls, truncated = [], []
    v1 = v2 = 0
    for entry in manifest.get("resources", []):
        if not isinstance(entry, dict):
            continue
        if entry.get("url"):
            urls.append(entry["url"])
            v1 += 1
            url = entry["url"]
        elif entry.get("resource"):
            urls.append(entry["resource"])
            v2 += 1
            url = entry["resource"]
        else:
            continue
        if _is_truncated(url, entry):
            truncated.append(url)
    return urls, v1, v2, truncated


def audit(source, allow_truncated=False):
    """Audit one manifest source. Returns True when it passes."""
    try:
        manifest = fetch_manifest(source)
    except Exception as exc:
        print(f"FAIL {source}: could not fetch/parse manifest ({exc})")
        return False
    urls, v1, v2, truncated = extract_endpoints(manifest)
    print(f"{source}: {len(urls)} endpoints (v1 'url': {v1}, v2 'resource': {v2})")
    ok = True
    if not urls:
        print(f"FAIL {source}: 0 endpoints extracted — the manifest shape "
              f"is probably not v1 'url' or v2 'resource', or the manifest "
              f"is empty. A silent 0 here means a directory lists nothing.")
        ok = False
    for url in truncated:
        print(f"TRUNCATED {source}: {url} — declared URL appears cut at "
              f"its first path parameter instead of carrying the full "
              f"colon-template; route-template checks will reject it.")
        if not allow_truncated:
            ok = False
    return ok


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("manifests", nargs="*", help="manifest URLs or local paths")
    ap.add_argument("--config", help="JSON file: {\"manifests\": [ ... ]}")
    ap.add_argument("--allow-truncated", action="store_true",
                    help="report truncated routes as warnings, not failures")
    args = ap.parse_args(argv)

    sources = list(args.manifests)
    if args.config:
        cfg = json.loads(Path(args.config).read_text())
        sources.extend(cfg.get("manifests", []))
    if not sources:
        ap.error("give at least one manifest URL/path or --config")

    results = [audit(s, allow_truncated=args.allow_truncated) for s in sources]
    if all(results):
        print(f"OK: {len(sources)} manifest(s) audited, no failures")
        return 0
    print(f"FAILED: {results.count(False)} of {len(sources)} manifest(s) failed the audit")
    return 1


if __name__ == "__main__":
    sys.exit(main())
