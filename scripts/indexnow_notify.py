#!/usr/bin/env python3
"""IndexNow URL-change notification for CONCRETE RESORT. Python stdlib only.

Detects added/changed/deleted URLs by comparing the generated sitemap and
per-page content hashes against the state saved after the last successful
notification, waits until the change is visible on the public site
(Cloudflare Pages deploy), then POSTs only the changed URLs to the
IndexNow global endpoint (https://api.indexnow.org/indexnow), which relays
to all participating search engines. Spec: https://www.indexnow.org/documentation

State and log live OUTSIDE the repository (not in docs/, never pushed):
  ~/workspace/goals/concrete-resort/hidden_files/indexnow-state.json
  ~/workspace/goals/concrete-resort/hidden_files/indexnow.log
Override with --state / --log. On failure the state is not advanced, so the
next run retries the same URLs. Unchanged URLs are never re-submitted.
"""
import argparse
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs"
CFG = json.loads((ROOT / "site.config.json").read_text())
BASE = CFG["base_url"].rstrip("/")
KEY = CFG.get("indexnow_key", "")
HOST = urlparse(BASE).netloc
ENDPOINT = "https://api.indexnow.org/indexnow"
DEFAULT_DIR = ROOT.parent / "goals" / "concrete-resort" / "hidden_files"
UA = {"User-Agent": "concrete-resort-indexnow-notify/1.0"}


def now_iso():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def log_line(log_path, record):
    record = {"at": now_iso(), **record}
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"warning: could not write log {log_path}: {e}", file=sys.stderr)
    return record


def current_state():
    """URL -> sha256 of the generated page file, for every sitemap URL."""
    root = ET.parse(OUT / "sitemap.xml").getroot()
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    state = {}
    for loc in (el.text for el in root.findall(".//sm:loc", ns)):
        target = OUT / loc[len(BASE):].lstrip("/")
        if loc.endswith("/"):
            target = target / "index.html"
        digest = hashlib.sha256(target.read_bytes()).hexdigest() if target.exists() else ""
        state[loc] = digest
    return state


def initial_targets(state):
    """First run: notify the key pages only, not the whole archive."""
    targets = [f"{BASE}{p}" for p in
               ["/", "/about/", "/events/", "/en/", "/en/about/", "/en/events/"]]
    dates = sorted({m.group(1) for u in state
                    if (m := re.search(r"/events/(\d{4}-\d{2}-\d{2})/$", u))})
    if dates:
        targets += [f"{BASE}/events/{dates[-1]}/", f"{BASE}/en/events/{dates[-1]}/"]
    return [u for u in targets if u in state]


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError):
        return None, ""


def deploy_visible(state, targets, deleted, wait_timeout):
    """Wait until the public site reflects the local build: key file served
    with the exact key, live sitemap URL set matches local, changed pages
    return 200 and deleted pages no longer return 200."""
    deadline = time.monotonic() + wait_timeout
    delay = 10
    while True:
        ok = True
        status, body = fetch(f"{BASE}/{KEY}.txt")
        if status != 200 or body.strip() != KEY:
            ok = False
        if ok:
            status, body = fetch(f"{BASE}/sitemap.xml")
            live = set(re.findall(r"<loc>([^<]+)</loc>", body)) if status == 200 else set()
            if live != set(state):
                ok = False
        if ok:
            for url in targets:
                if url in deleted:
                    continue
                status, _ = fetch(url)
                if status != 200:
                    ok = False
                    break
        if ok:
            for url in deleted:
                status, _ = fetch(url)
                if status == 200:
                    ok = False
                    break
        if ok:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(min(delay, max(1, deadline - time.monotonic())))
        delay = min(delay * 2, 60)


def submit(urls, retries=3):
    """POST to IndexNow; retry transient failures with exponential backoff.
    Returns (status, attempts). 200/202 mean accepted."""
    payload = json.dumps({
        "host": HOST,
        "key": KEY,
        "keyLocation": f"{BASE}/{KEY}.txt",
        "urlList": urls,
    }).encode("utf-8")
    status = None
    for attempt in range(1, retries + 2):
        req = urllib.request.Request(
            ENDPOINT, data=payload, method="POST",
            headers={**UA, "Content-Type": "application/json; charset=utf-8"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                status = r.status
                r.read()
        except urllib.error.HTTPError as e:
            status = e.code
            e.read()
        except (urllib.error.URLError, TimeoutError, OSError):
            status = None
        if status in (200, 202):
            return status, attempt
        transient = status is None or status == 429 or (status and status >= 500)
        if not transient or attempt > retries:
            return status, attempt
        time.sleep(min(5 * 2 ** (attempt - 1), 60))
    return status, retries + 1


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--state", type=Path, default=DEFAULT_DIR / "indexnow-state.json")
    ap.add_argument("--log", type=Path, default=DEFAULT_DIR / "indexnow.log")
    ap.add_argument("--wait-timeout", type=int, default=300,
                    help="seconds to wait for the deploy to be visible (default 300)")
    ap.add_argument("--no-wait", action="store_true",
                    help="skip the public-site visibility check")
    ap.add_argument("--dry-run", action="store_true",
                    help="print target URLs without submitting or saving state")
    args = ap.parse_args()

    if not KEY:
        print("indexnow_key missing in site.config.json", file=sys.stderr)
        return 1
    if not (OUT / "sitemap.xml").exists():
        print("docs/sitemap.xml missing; run scripts/generate.py first", file=sys.stderr)
        return 1

    state = current_state()
    previous = None
    if args.state.exists():
        try:
            previous = json.loads(args.state.read_text()).get("urls")
        except (OSError, json.JSONDecodeError) as e:
            print(f"state file unreadable ({e}); treating as first run", file=sys.stderr)

    if previous is None:
        targets, deleted = initial_targets(state), []
        mode = "initial"
    else:
        changed = [u for u, h in state.items() if previous.get(u) != h]
        deleted = [u for u in previous if u not in state]
        targets, mode = changed + deleted, "diff"

    if not targets:
        log_line(args.log, {"mode": mode, "urls": 0, "result": "no-changes"})
        print("IndexNow: no changed URLs, nothing to submit")
        return 0

    if args.dry_run:
        print(f"IndexNow dry-run ({mode}): {len(targets)} URLs")
        for u in targets:
            print(f"  {u}{' (deleted)' if u in deleted else ''}")
        return 0

    if not args.no_wait and not deploy_visible(state, targets, set(deleted), args.wait_timeout):
        log_line(args.log, {"mode": mode, "urls": len(targets),
                            "result": "deploy-not-visible", "urlList": targets})
        print("IndexNow: public site does not reflect the build yet; "
              "state not advanced, will retry next run", file=sys.stderr)
        return 1

    results = []
    for i in range(0, len(targets), 10000):
        status, attempts = submit(targets[i:i + 10000])
        results.append({"status": status, "attempts": attempts,
                        "count": len(targets[i:i + 10000])})
        if status not in (200, 202):
            log_line(args.log, {"mode": mode, "urls": len(targets),
                                "result": "submit-failed", "batches": results,
                                "urlList": targets})
            print(f"IndexNow: submission failed (HTTP {status}); "
                  "state not advanced, will retry next run", file=sys.stderr)
            return 1

    args.state.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.state.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(
        {"host": HOST, "updated_at": now_iso(), "urls": state},
        ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(args.state)
    log_line(args.log, {"mode": mode, "urls": len(targets), "result": "submitted",
                        "batches": results, "urlList": targets})
    print(f"IndexNow: submitted {len(targets)} URLs ({mode}), "
          f"HTTP {results[-1]['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
