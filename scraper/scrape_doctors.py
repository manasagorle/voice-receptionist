"""
Scraper for Sakra World Hospital's public doctor directory.
Source: https://www.sakraworldhospital.com/doctors

WHAT THIS SCRAPES (per doctor card):
  - name            (the "Dr. X" heading on each card)
  - raw_title       (the line directly under the name, e.g. "Director - Orthopaedics")
  - profile_url     (link wrapping the doctor's photo -> their full profile page)
  - booking_url     (the "Book an Appointment" link, when present and not a dead "#")

WHY STRUCTURAL SELECTORS, NOT CSS CLASSES:
The site's CSS classes can change on any redesign without notice, but the
document structure (an <h3> per doctor, preceded by a linked photo, followed
by a title line and a booking link) is more stable. If selectors stop
matching, re-run with --debug to see the real HTML and adjust
parse_doctor_cards() below.

PAGINATION: auto-detects the last page by fetching forward until a page
returns zero doctor cards (or a request fails outright), rather than trusting
a hardcoded page count.

DEPARTMENT IS NOT ON THIS PAGE -- see map_departments.py for that step.

USAGE:
  python scrape_doctors.py --out raw_doctors.json                 # auto-detect pages
  python scrape_doctors.py --pages 3 --out raw_doctors.json       # fetch exactly 3 pages
  python scrape_doctors.py --pages 1 --out raw_doctors.json --debug

Respectful scraping: 1.5s delay between requests by default, descriptive
User-Agent. Don't re-run unnecessarily -- cache raw_doctors.json.
"""

import argparse
import json
import sys
import time

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.sakraworldhospital.com/doctors"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; SakraDoctorDirectoryResearchBot/1.0; "
        "academic/engineering-assignment use; contact: set-your-email-here)"
    )
}


def fetch_page(page_num: int) -> str:
    url = BASE_URL if page_num == 1 else f"{BASE_URL}?page={page_num}"
    resp = requests.get(url, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    return resp.text


def parse_doctor_cards(html: str, debug: bool = False):
    soup = BeautifulSoup(html, "lxml")
    doctors = []
    headings = soup.find_all("h3")

    if debug and headings:
        print("--- DEBUG: first heading's surrounding HTML ---")
        print(headings[0].parent.prettify()[:1500])
        print("--- END DEBUG ---")

    for h3 in headings:
        name = h3.get_text(strip=True)
        if not name.startswith(("Dr.", "Prof.", "Ms.", "Mr.")):
            continue

        card = h3.parent
        depth = 0
        while card and not card.find("img") and depth < 4:
            card = card.parent
            depth += 1
        if card is None:
            card = h3.parent

        profile_url = None
        img_tag = card.find("img") if card else None
        if img_tag:
            photo_link = img_tag.find_parent("a", href=True)
            if photo_link:
                profile_url = photo_link["href"]
        if profile_url is None:
            for a in (card.find_all("a", href=True) if card else []):
                if "/doctors/" in a["href"] and "book-consult" not in a["href"]:
                    profile_url = a["href"]
                    break

        title = ""
        next_el = h3.find_next_sibling()
        while next_el and next_el.name not in ("h3",):
            text = next_el.get_text(strip=True)
            if text and "Book an Appointment" not in text:
                title = text
                break
            next_el = next_el.find_next_sibling()

        booking_link_tag = h3.find_next("a", string=lambda s: s and "Book an Appointment" in s)
        if not booking_link_tag:
            booking_link_tag = h3.find_next("a", href=lambda h: h and "book-consult" in h)
        booking_url = booking_link_tag["href"] if booking_link_tag else None
        has_booking_url = bool(booking_url and booking_url != "#")

        doctors.append({
            "name": name,
            "raw_title": title,
            "profile_url": profile_url,
            "booking_url": booking_url if has_booking_url else None,
            "has_booking_url": has_booking_url,
        })

    return doctors


def scrape_all_pages(max_pages: int, delay: float, debug: bool, fixed_pages: int | None = None):
    all_doctors = []
    seen_names = set()
    page_range = range(1, (fixed_pages or max_pages) + 1)

    for page_num in page_range:
        print(f"Fetching page {page_num}...", file=sys.stderr)
        try:
            html = fetch_page(page_num)
        except requests.RequestException as e:
            print(f"  Failed to fetch page {page_num}: {e}. Stopping.", file=sys.stderr)
            break

        doctors = parse_doctor_cards(html, debug=(debug and page_num == 1))

        if not fixed_pages and not doctors:
            print(f"  Page {page_num} had zero doctor cards. Assuming end of pagination.", file=sys.stderr)
            break

        new_count = 0
        for d in doctors:
            if d["name"] not in seen_names:
                seen_names.add(d["name"])
                all_doctors.append(d)
                new_count += 1
        print(f"  Found {len(doctors)} cards, {new_count} new doctors.", file=sys.stderr)

        if page_num < page_range.stop - 1:
            time.sleep(delay)

    return all_doctors


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pages", type=int, default=None,
                         help="Fetch exactly this many pages. Omit to auto-detect the last page.")
    parser.add_argument("--max-pages", type=int, default=40,
                         help="Safety cap when auto-detecting")
    parser.add_argument("--out", default="raw_doctors.json")
    parser.add_argument("--delay", type=float, default=1.5)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    all_doctors = scrape_all_pages(
        max_pages=args.max_pages, delay=args.delay, debug=args.debug, fixed_pages=args.pages
    )

    with open(args.out, "w") as f:
        json.dump(all_doctors, f, indent=2)

    print(f"\nWrote {len(all_doctors)} unique doctors to {args.out}", file=sys.stderr)
    if not all_doctors:
        print(
            "\nWARNING: zero doctors parsed. Re-run with --debug --pages 1 to "
            "inspect the raw HTML and fix parse_doctor_cards() if the site changed.",
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()