#!/usr/bin/env python3
"""Writes a test run's summary (test counts, and line and branch coverage) to the GitHub Actions job summary.

Used by the test-<app>.yml workflows (spec 0016). It reads the reports the test runners wrote:

  test-summary.py --title core-api --junit 'build/test-results/test/*.xml' --jacoco build/reports/jacoco/test/x.xml
  test-summary.py --title admin-cli --junit reports/junit.xml --cobertura reports/coverage.xml

Coverage is reported only, with no threshold. Missing reports (e.g. the tests didn't run) are reported as such,
and never fail the step: the test step's own result is what fails the job. Standard library only; the reports are
the run's own output.
"""

import argparse
import glob
import os
import sys
import xml.etree.ElementTree as ET  # noqa: S405 - parses reports this CI run just wrote, not untrusted input


def junit_counts(pattern):
    """(tests, failures, errors, skipped) summed over the JUnit XML files matching pattern, or None if none"""
    files = sorted(glob.glob(pattern))
    if not files:
        return None
    totals = [0, 0, 0, 0]
    for path in files:
        root = ET.parse(path).getroot()  # noqa: S314 - see the import
        suites = [root] if root.tag == "testsuite" else root.iter("testsuite")
        for suite in suites:
            for i, attribute in enumerate(("tests", "failures", "errors", "skipped")):
                totals[i] += int(suite.get(attribute, 0))
    return tuple(totals)


def jacoco_coverage(path):
    """(line %, branch %) from a JaCoCo XML report"""
    root = ET.parse(path).getroot()  # noqa: S314 - see the import
    percents = {}
    for counter in root.findall("counter"):
        missed, covered = int(counter.get("missed")), int(counter.get("covered"))
        if missed + covered:
            percents[counter.get("type")] = 100 * covered / (missed + covered)
    return percents.get("LINE"), percents.get("BRANCH")


def cobertura_coverage(path):
    """(line %, branch %) from a Cobertura XML report (coverage.py, Vitest)"""
    root = ET.parse(path).getroot()  # noqa: S314 - see the import
    return 100 * float(root.get("line-rate", 0)), 100 * float(root.get("branch-rate", 0))


def percent(value):
    return "n/a" if value is None else f"{value:.1f}%"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--title", required=True)
    parser.add_argument("--junit", help="glob of JUnit XML reports")
    coverage = parser.add_mutually_exclusive_group()
    coverage.add_argument("--jacoco", help="JaCoCo XML report")
    coverage.add_argument("--cobertura", help="Cobertura XML report")
    args = parser.parse_args()

    lines = [f"### Tests ({args.title})", ""]
    counts = junit_counts(args.junit) if args.junit else None
    if args.junit and counts is None:
        lines.append("No test results found (did the tests run?).")
    elif counts:
        tests, failures, errors, skipped = counts
        passed = tests - failures - errors - skipped
        lines += [
            "| Tests | Passed | Failed | Errors | Skipped |",
            "|-|-|-|-|-|",
            f"| {tests} | {passed} | {failures} | {errors} | {skipped} |",
            "",
        ]

    report = args.jacoco or args.cobertura
    if report:
        if os.path.exists(report):
            line, branch = jacoco_coverage(report) if args.jacoco else cobertura_coverage(report)
            lines.append(f"Coverage (reported, no threshold): **{percent(line)}** of lines, {percent(branch)} of branches.")
        else:
            lines.append("No coverage report found.")

    text = "\n".join(lines) + "\n"
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
