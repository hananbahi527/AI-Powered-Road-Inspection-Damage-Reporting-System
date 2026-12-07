from app.mapping.map_view import save_map_html
from app.reports.duplicates import find_possible_duplicates

sample_reports = [
    {
        "report_id": 1,
        "latitude": 29.9792,
        "longitude": 31.1342,
        "damage_type": "pothole",
        "confidence": 0.92,
        "timestamp": "2026-12-07 10:00",
    },
    {
        "report_id": 2,
        "latitude": 29.97925,
        "longitude": 31.13422,
        "damage_type": "Pothole ",
        "confidence": 0.88,
        "timestamp": "2026-12-07 10:05",
    },
    {
        "report_id": 3,
        "latitude": None,
        "longitude": None,
        "damage_type": "crack",
        "timestamp": "2026-12-07 10:10",
    },
    {
        "report_id": 5,
        "latitude": 29.97922,
        "longitude": 31.13421,
        "damage_type": "crack",  # Nearby coordinate, different damage type
        "timestamp": "2026-12-07 10:15",
    },
    {
        "report_id": 6,
        "latitude": 30.0444,
        "longitude": 31.2357,
        "damage_type": "pothole",  # Same damage type, far beyond threshold
        "timestamp": "2026-12-07 10:20",
    },
]

incoming_report = {
    "report_id": 4,
    "latitude": 29.97923,
    "longitude": 31.13425,
    "damage_type": "pothole",
    "confidence": 0.95,
    "timestamp": "2026-12-07 10:07",
}


def run_tests() -> None:
    """Run manual checks for duplicate detection and map rendering."""
    duplicates = find_possible_duplicates(incoming_report, sample_reports)
    print(f"Possible duplicates for report #{incoming_report['report_id']}: {len(duplicates)}")
    for dup in duplicates:
        print(
            f"- Matches report #{dup['report_id']} | "
            f"Distance: {dup['distance_meters']} m | "
            f"Types: {dup['matched_damage_types']}"
        )

    # Verify empty existing reports returns no duplicates
    empty_dups = find_possible_duplicates(incoming_report, [])
    assert empty_dups == [], "Expected empty list when no existing reports are provided"

    map_file = save_map_html(sample_reports + [incoming_report], "test_damage_map.html")
    print(f"Map generated successfully: {map_file}")


if __name__ == "__main__":
    run_tests()