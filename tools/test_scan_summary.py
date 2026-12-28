import unittest

from tools.scan_summary import summarize


def report(*items, kind="os-pkgs"):
    return {"Metadata": {"OS": {"Family": "alpine", "Name": "3.25.1"}},
            "Results": [{"Class": kind, "Vulnerabilities": list(items)}, {"Class": "lang-pkgs"}]}


def finding(identifier, severity, **extra):
    return {"VulnerabilityID": identifier, "Severity": severity, "PkgName": "example",
            "InstalledVersion": "1.0", **extra}


class ScanSummaryTests(unittest.TestCase):
    def test_unfixed_and_fixed_findings_are_reported(self):
        total, details = summarize("gateway", report(
            finding("CVE-1", "HIGH", FixedVersion="1.1"),
            finding("CVE-2", "CRITICAL", Status="will_not_fix"),
            finding("CVE-3", "HIGH"), finding("CVE-4", "LOW")))
        self.assertIn("1 CRITICAL, 2 HIGH, 0 MEDIUM, 1 LOW, 0 UNKNOWN", total)
        self.assertEqual(details, ["example 1.0: CVE-1 HIGH fixed in 1.1, "
                                   "CVE-2 CRITICAL will_not_fix, CVE-3 HIGH no fix listed, "
                                   "CVE-4 LOW no fix listed"])

    def test_clean_scan_has_zero_counts(self):
        total, details = summarize("gateway", report())
        self.assertIn("0 CRITICAL, 0 HIGH", total)
        self.assertEqual(details, [])

    def test_unrecognized_operating_system_is_not_a_clean_scan(self):
        for data in ({}, {"Results": None}, report(kind="lang-pkgs")):
            with self.assertRaises(ValueError):
                summarize("gateway", data)


if __name__ == "__main__":
    unittest.main()
