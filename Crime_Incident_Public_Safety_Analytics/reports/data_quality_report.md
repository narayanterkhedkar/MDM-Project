# Data Quality Report

Scope: supplied Chicago incidents, 2024–2025. Exact duplicate rows are removed. Repeated Case Number values are separately flagged and retained because they are not assumed to be duplicate incidents. Missing descriptive/geographic values are retained; coordinates are not imputed.

## Summary

|                                 |   value |
|:--------------------------------|--------:|
| source_rows                     |  496879 |
| selected_period_rows            |  496879 |
| date_parse_errors               |       0 |
| exact_duplicates_detected       |       0 |
| case_number_duplicates_detected |      50 |
| curated_rows                    |  496879 |
| missing_coordinates             |    4766 |
| missing_location_description    |    2412 |
| missing_community_area          |      16 |
| missing_district                |       0 |
| arrests                         |   74236 |
| domestic                        |   92815 |
| night                           |  129651 |

## Missing values by source field

| column               | dtype   |   missing_count |   missing_pct |
|:---------------------|:--------|----------------:|--------------:|
| ID                   | int64   |               0 |   0           |
| Case Number          | object  |               0 |   0           |
| Date                 | object  |               0 |   0           |
| Block                | object  |               0 |   0           |
| IUCR                 | object  |               0 |   0           |
| Primary Type         | object  |               0 |   0           |
| Description          | object  |               0 |   0           |
| Location Description | object  |            2412 |   0.0048543   |
| Arrest               | bool    |               0 |   0           |
| Domestic             | bool    |               0 |   0           |
| Beat                 | int64   |               0 |   0           |
| District             | int64   |               0 |   0           |
| Ward                 | float64 |               1 |   2.01256e-06 |
| Community Area       | float64 |              16 |   3.2201e-05  |
| FBI Code             | object  |               0 |   0           |
| X Coordinate         | float64 |            4766 |   0.00959187  |
| Y Coordinate         | float64 |            4766 |   0.00959187  |
| Year                 | int64   |               0 |   0           |
| Updated On           | object  |               0 |   0           |
| Latitude             | float64 |            4766 |   0.00959187  |
| Longitude            | float64 |            4766 |   0.00959187  |
| Location             | object  |            4766 |   0.00959187  |

## Curation decisions
- Filter to incident years 2024 and 2025.
- Exact duplicate rows removed; case-number repeats separately reported.
- Missing categorical labels are represented as Unknown during grouping.
- Missing Arrest/Domestic flags treated as false for derived indicators, a handling choice not proof of absence.
- Missing coordinates are not imputed.
- Night flag 22:00–04:59.
- No population denominator; volume is not a crime-risk rate.
