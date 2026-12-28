"""Summarize a Trivy JSON report without hiding unresolved findings."""
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import sys

SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN")


def summarize(label, report):
    """Return a one-line count and detail lines for high and critical packages."""
    results = report.get("Results") or []
    if not any(result.get("Class") == "os-pkgs" for result in results):
        # Zero findings mean nothing when the scanner did not recognize the OS.
        raise ValueError(f"{label}: no operating system packages were scanned")
    counts, packages = Counter(), defaultdict(list)
    for result in results:
        for item in result.get("Vulnerabilities") or []:
            counts[item["Severity"]] += 1
            if item["Severity"] in ("CRITICAL", "HIGH"):
                packages[item["PkgName"], item["InstalledVersion"]].append(item)
    system = (report.get("Metadata") or {}).get("OS") or {}
    total = (f"{label} ({system.get('Family', 'unknown')} {system.get('Name', '')}): "
             + ", ".join(f"{counts[name]} {name}" for name in SEVERITIES))
    details = []
    for (name, version), items in sorted(packages.items()):
        ids = ", ".join(sorted(
            f"{item['VulnerabilityID']} {item['Severity']} "
            + (f"fixed in {item['FixedVersion']}" if item.get("FixedVersion")
               else item.get("Status") or "no fix listed")
            for item in items))
        details.append(f"{name} {version}: {ids}")
    return total, details


def main(label, path):
    total, details = summarize(label, json.loads(Path(path).read_text(encoding="utf-8")))
    print(total, *details, sep="\n")
    if os.getenv("GITHUB_ACTIONS") == "true":
        # Annotations stay readable on public runs without signing in.
        message = "%0A".join(line.replace("%", "%25") for line in [total, *details])
        print(f"::notice title=Image scan {label}::{message}")
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as output:
            output.write("\n".join([f"### {total}", "", *(f"- {line}" for line in details)]) + "\n\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
