"""Read public PyPI/OSV metadata for a hash lock without installing or importing packages.

Run before installing the locked public dependencies. This complements, rather than
replaces, maintainer-advisory and recent supply-chain incident review.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import hashlib
import json
import re
import urllib.request
from pathlib import Path


def fetch(url: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url, data=data,
        headers={"User-Agent": "Fieldnote-dependency-review/0.1", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=40) as response:
        return json.load(response)


def inspect_package(item: tuple[str, str]) -> dict:
    name, version = item
    info = fetch(f"https://pypi.org/pypi/{name}/{version}/json")
    files = info["urls"]
    return {
        "name": name, "version": version,
        "metadata_url": f"https://pypi.org/pypi/{name}/{version}/json",
        "requires_python": info["info"].get("requires_python"),
        "project_urls": info["info"].get("project_urls"),
        "pypi_vulnerabilities": info.get("vulnerabilities", []),
        "files": [{"filename": f["filename"], "sha256": f["digests"]["sha256"],
                   "yanked": f["yanked"], "uploaded": f["upload_time_iso_8601"]} for f in files],
    }


def unaccepted(finding: dict, accepted: list[dict], today: dt.date) -> str:
    """Why a finding still fails the audit, or an empty string when it is an accepted one.

    An acceptance covers one exact version and the listed advisories, only while
    no fixed release exists and only until its date.
    """
    entry = next((item for item in accepted if (item["package"], item["version"]) == (finding["name"], finding["version"])), None)
    if entry is None:
        return "not accepted"
    if finding.get("yanked"):
        return "the release was withdrawn"
    if today > dt.date.fromisoformat(entry["expires"]):
        return f"the acceptance ended on {entry['expires']}"
    if fixed := sorted({version for item in finding["pypi"] for version in item.get("fixed_in") or []}):
        return f"a fixed version exists: {', '.join(fixed)}"
    found = {item["id"] for item in finding["osv"]} | {item["id"] for item in finding["pypi"]}
    return f"new advisories: {', '.join(new)}" if (new := sorted(found - set(entry["advisories"]))) else ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lock", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--accepted", type=Path, default=Path(__file__).with_name("accepted_advisories.json"))
    args = parser.parse_args()
    accepted = json.loads(args.accepted.read_text(encoding="utf-8"))
    content = args.lock.read_text(encoding="utf-8")
    packages = re.findall(r"^([a-zA-Z0-9_.-]+)(?:\[[^\]]+\])?==([^\s;\\]+)", content, re.M)
    if not packages:
        raise SystemExit("No exact package pins found; refusing empty audit.")
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        rows = list(executor.map(inspect_package, packages))
    queries = [{"package": {"ecosystem": "PyPI", "name": n}, "version": v} for n, v in packages]
    osv = fetch("https://api.osv.dev/v1/querybatch", {"queries": queries})["results"]
    findings = []
    for row, result in zip(rows, osv, strict=True):
        row["osv"] = result.get("vulns", [])
        yanked = all(f["yanked"] for f in row["files"])
        if row["pypi_vulnerabilities"] or row["osv"] or yanked:
            findings.append({"name": row["name"], "version": row["version"], "osv": row["osv"],
                             "pypi": row["pypi_vulnerabilities"], "yanked": yanked})
    today = dt.datetime.now(dt.UTC).date()
    for finding in findings:
        finding["blocking"] = unaccepted(finding, accepted, today)
    blocking = [finding for finding in findings if finding["blocking"]]
    report = {"checked_at_utc": dt.datetime.now(dt.UTC).isoformat(),
              "lock_sha256": hashlib.sha256(args.lock.read_bytes()).hexdigest(),
              "scope": "Public PyPI registry and OSV metadata; no installation or package execution",
              "packages": rows, "findings": findings,
              "caveat": "No advisory result guarantees safety; review provenance and current maintainer incidents separately."}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Reviewed {len(rows)} exact pins; {len(blocking)} packages require finding review, {len(findings) - len(blocking)} accepted for now. Report: {args.output}")
    for finding in findings:
        print(json.dumps(finding) if finding["blocking"] else f"Accepted for now: {finding['name']} {finding['version']}")
    return 1 if blocking else 0


if __name__ == "__main__":
    raise SystemExit(main())
