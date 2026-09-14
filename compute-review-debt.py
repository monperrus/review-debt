#!/usr/bin/env python3
"""
Compute review debt from a DBLP profile.

Model: each published paper consumed REVIEWS_PER_PAPER peer reviews.
Responsibility is shared equally among non-first authors (the first author
is assumed to be a student and bears no review debt). For single-author
papers the sole author is fully responsible.
"""

import sys
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from urllib.request import urlopen, Request

REVIEWS_PER_PAPER = 3  # typical reviewers assigned per submission

# DBLP requires every API request to carry an ``app=<app-name>_<version>``
# query parameter identifying the calling application.
DBLP_APP = "review-debt_1.0"


def get_pid_from_url(url: str) -> str:
    match = re.search(r'pid/([\w/]+?)(?:\.html)?$', url)
    if not match:
        raise ValueError(f"Cannot extract PID from URL: {url}")
    return match.group(1)


def fetch_xml(pid: str) -> ET.Element:
    api_url = f"https://dblp.org/pid/{pid}.xml?app={DBLP_APP}"
    print(f"Fetching {api_url} ...", file=sys.stderr)
    req = Request(api_url, headers={"User-Agent": "review-debt-calculator/1.0"})
    with urlopen(req, timeout=30) as resp:
        return ET.fromstring(resp.read())


def get_name_variants(root: ET.Element) -> set[str]:
    """Collect all name variants for the profile owner."""
    variants = set()
    canonical = root.get("name")
    if canonical:
        variants.add(canonical)
    for person in root.findall("person"):
        for author in person.findall("author"):
            if author.text:
                variants.add(author.text)
    return variants


def author_share(pub: ET.Element, names: set[str]) -> float:
    """
    Return this person's fractional review debt for one publication.

    Rules:
    - Solo-author paper → full debt.
    - When the profile owner is NOT first author: the first author is assumed
      to be a student (owes 0); debt is split equally among the remaining n-1
      authors.
    - When the profile owner IS first author: the "student exemption" does not
      apply to them; debt is split equally among all n authors.
    """
    authors = [a.text for a in pub.findall("author") if a.text]
    n = len(authors)
    if n == 0:
        return 0.0
    if n == 1:
        return float(REVIEWS_PER_PAPER)
    is_first = authors[0] in names
    if is_first:
        # Profile owner led this paper — share debt equally among all authors.
        return REVIEWS_PER_PAPER / n
    # Profile owner is a non-first co-author; first author is a student (owes 0).
    return REVIEWS_PER_PAPER / (n - 1)


def tally_publications(root: ET.Element, names: set[str]) -> tuple[dict, dict]:
    journals: dict[str, float] = defaultdict(float)
    conferences: dict[str, float] = defaultdict(float)

    for r in root.iter("r"):
        for pub in r:
            share = author_share(pub, names)
            if share == 0.0:
                continue
            tag = pub.tag
            if tag == "article":
                venue = pub.findtext("journal") or "Unknown Journal"
                if venue == "CoRR":
                    continue
                journals[venue] += share
            elif tag == "inproceedings":
                venue = pub.findtext("booktitle") or "Unknown Conference"
                conferences[venue] += share

    return dict(journals), dict(conferences)


def print_debt_table(label: str, debt_by_venue: dict[str, float]) -> float:
    if not debt_by_venue:
        return 0.0
    print(f"\n=== {label} ===")
    print(f"{'Venue':<55} {'Reviews to write':>16}")
    print("-" * 73)
    total = 0.0
    for venue, debt in sorted(debt_by_venue.items(), key=lambda x: -x[1]):
        total += debt
        print(f"{venue:<55} {debt:>16.1f}")
    print("-" * 73)
    print(f"{'TOTAL':<55} {total:>16.1f}")
    return total


def main():
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <dblp-profile-url>", file=sys.stderr)
        sys.exit(1)

    url = sys.argv[1]
    if not url.startswith("http"):
        url = "https://" + url

    pid = get_pid_from_url(url)
    root = fetch_xml(pid)

    author_name = root.get("name", pid)
    names = get_name_variants(root)

    journals, conferences = tally_publications(root, names)

    j_debt = sum(journals.values())
    c_debt = sum(conferences.values())

    print(f"\nReview debt report for: {author_name}")
    print(f"Assumption: {REVIEWS_PER_PAPER} reviewers per paper, "
          f"debt split among non-first authors (first author = student, owes 0)")

    print_debt_table("Journals", journals)
    print_debt_table("Conferences / Workshops", conferences)

    print(f"\n{'='*73}")
    print(f"Grand total: {j_debt + c_debt:.1f} reviews owed "
          f"({j_debt:.1f} for journals, {c_debt:.1f} for conferences)")
    print("\nNote: this estimate is a lower bound. It does not account for the "
          "review debt incurred by rejected submissions, which are not visible "
          "in DBLP.")


if __name__ == "__main__":
    main()
