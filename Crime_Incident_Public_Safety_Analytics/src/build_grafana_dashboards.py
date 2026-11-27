"""Generate and optionally publish the integrated Grafana crime-analytics dashboards."""

import argparse
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "dashboards" / "grafana"
CH = {"type": "grafana-clickhouse-datasource", "uid": "crime-clickhouse"}
PG = {"type": "postgres", "uid": "crime-postgres"}
INCIDENTS = "crime_analytics.incidents"
ALL_FILTERS = """
 AND ('$crime_type' = 'All' OR crime_type = '$crime_type')
 AND ('$district' = 'All' OR district = '$district')
 AND ('$time_band' = 'All' OR time_band = '$time_band')
"""

STAR_SCHEMA = """```text
                         DimDate
                           PK datekey
                              |
DimTime ----- FactCrimeIncident ----- DimCrimeType
PK timekey   PK incidentkey            PK crimetypekey
             FK datekey                |
             FK timekey                IUCR, primarytype,
             FK crimetypekey           description, FBICode
             FK locationkey
             FK contextkey
             Measures: incidentcount, arrestcount,
                       domesticcount, nightcount
                  |                 |
             DimLocation      DimIncidentContext
             PK locationkey   PK contextkey
             district, beat,  arrest/domestic/night
             ward, community,
             location group
```"""

SNOWFLAKE_SCHEMA = """```text
FactCrimeSnowflake
  FK datekey -> DimDate -> DimMonth -> DimYear
  FK timekey -> DimTime
  FK crimecategorykey -> DimCrimeCategory
  FK crimetypekey -> DimCrimeType -> DimCrimeDescription
  FK districtkey -> DimDistrict
  FK beatkey -> DimBeat -> DimDistrict
  FK communityareakey -> DimCommunityArea -> DimDistrict
  FK geographykey -> DimGeography -> district / beat / ward / community area
  FK locationtypekey -> DimLocationType
  Measures: incidentcount, arrestflag, domesticflag, nightflag

CrimeCategoryGroup is a derived educational grouping. The normalized
dimensions are ClickHouse views over the loaded incident data; counts are live.
```"""

CONSTELLATION_SCHEMA = """```text
                         DimDate
                        /       \\
                       /         \\
FactCrimeIncident --- DimGeography --- FactAreaDailyPublicSafety
  grain: source incident              grain: date x district x community area
  count, arrest, domestic,            count, arrest, domestic, night,
  night measures                      distinct crime types

The facts share date and district/community-area geography keys. Time,
crime type, and incident context are specific to the incident-level fact.

The area fact is aggregated from incident records; do not sum it together
with the incident fact in the same total.
```"""


def variable(name, label, query):
    return {
        "allValue": "All",
        "current": {"selected": True, "text": "All", "value": "All"},
        "datasource": CH,
        "definition": query,
        "hide": 0,
        "includeAll": True,
        "label": label,
        "multi": False,
        "name": name,
        "options": [],
        "query": query,
        "refresh": 1,
        "sort": 1,
        "type": "query",
    }


def template_variables(include_algorithm=False):
    items = [
        variable(
            "crime_type",
            "Crime type",
            f"SELECT DISTINCT crime_type FROM {INCIDENTS} ORDER BY crime_type",
        ),
        variable(
            "district",
            "District",
            f"SELECT DISTINCT district FROM {INCIDENTS} ORDER BY district",
        ),
        variable(
            "time_band",
            "Time band",
            f"SELECT DISTINCT time_band FROM {INCIDENTS} ORDER BY time_band",
        ),
    ]
    if include_algorithm:
        items.append(
            variable(
                "algorithm",
                "Algorithm",
                "SELECT DISTINCT algorithm FROM crime_analytics.association_run_metrics ORDER BY algorithm",
            )
        )
    return items


def target(sql, datasource=CH, query_format=1, ref_id="A"):
    result = {
        "datasource": datasource,
        "rawSql": sql,
        "refId": ref_id,
    }
    if datasource == CH:
        result.update(
            {
                "format": query_format,
                "meta": {"builderOptions": {"fields": [], "limit": 1000, "mode": "list"}},
                "queryType": "sql",
            }
        )
    else:
        result.update(
            {
                "format": "time_series" if query_format == 0 else "table",
                "rawQuery": True,
            }
        )
    return result


def panel(
    panel_id,
    title,
    sql=None,
    kind="table",
    datasource=CH,
    x=0,
    y=0,
    w=12,
    h=8,
    unit="short",
    description="",
    content=None,
):
    result = {
        "id": panel_id,
        "title": title,
        "type": kind,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "datasource": datasource,
        "description": description,
        "pluginVersion": "13.3.2",
    }
    if kind == "text":
        result["options"] = {"content": content or "", "mode": "markdown"}
        return result
    result["targets"] = [
        target(sql, datasource, 0 if kind == "timeseries" else 1)
    ]
    result["fieldConfig"] = {
        "defaults": {
            "color": {"mode": "palette-classic"},
            "mappings": [],
            "thresholds": {
                "mode": "absolute",
                "steps": [{"color": "green", "value": None}],
            },
            "unit": unit,
        },
        "overrides": [],
    }
    if kind == "stat":
        result["options"] = {
            "colorMode": "value",
            "graphMode": "area",
            "justifyMode": "auto",
            "orientation": "auto",
            "reduceOptions": {
                "calcs": ["lastNotNull"],
                "fields": "",
                "values": False,
            },
            "textMode": "auto",
        }
    elif kind == "timeseries":
        result["fieldConfig"]["defaults"]["custom"] = {
            "axisBorderShow": False,
            "axisColorMode": "text",
            "axisLabel": "",
            "axisPlacement": "auto",
            "drawStyle": "line",
            "fillOpacity": 14,
            "gradientMode": "opacity",
            "lineInterpolation": "smooth",
            "lineWidth": 2,
            "pointSize": 3,
            "showPoints": "never",
            "spanNulls": False,
            "stacking": {"group": "A", "mode": "none"},
            "thresholdsStyle": {"mode": "off"},
        }
        result["options"] = {
            "legend": {
                "calcs": ["sum"],
                "displayMode": "list",
                "placement": "bottom",
                "showLegend": True,
            },
            "tooltip": {"mode": "multi", "sort": "desc"},
        }
    elif kind == "barchart":
        result["fieldConfig"]["defaults"]["custom"] = {
            "axisBorderShow": False,
            "axisColorMode": "text",
            "axisLabel": "",
            "axisPlacement": "auto",
            "fillOpacity": 82,
            "gradientMode": "none",
            "lineWidth": 1,
        }
        result["options"] = {
            "barRadius": 0.1,
            "barWidth": 0.8,
            "fullHeight": False,
            "groupWidth": 0.72,
            "legend": {"showLegend": False},
            "orientation": "horizontal",
            "showValue": "auto",
            "stacking": "none",
            "tooltip": {"mode": "single", "sort": "desc"},
        }
    elif kind == "geomap":
        result["options"] = {
            "basemap": {"name": "Dark", "type": "xyz", "config": {}},
            "controls": {
                "showZoom": True,
                "mouseWheelZoom": False,
                "showAttribution": False,
            },
            "layers": [
                {
                    "type": "markers",
                    "name": "Reported incident locations",
                    "config": {
                        "showLegend": True,
                        "style": {
                            "color": {"fixed": "dark-orange"},
                            "opacity": {"fixed": 0.65},
                            "size": {"fixed": 6},
                        },
                    },
                    "location": {
                        "mode": "coords",
                        "latitude": "latitude",
                        "longitude": "longitude",
                    },
                    "tooltip": {"mode": "details"},
                }
            ],
            "tooltip": {"mode": "details"},
            "view": {"id": "coordinates", "lat": 41.88, "lon": -87.63, "zoom": 9},
        }
    else:
        result["options"] = {
            "showHeader": True,
            "cellHeight": "sm",
            "footer": {"show": False},
        }
    return result


def stat(panel_id, title, sql, unit="short", datasource=CH, description=""):
    return panel(
        panel_id,
        title,
        sql,
        "stat",
        datasource,
        w=6,
        h=4,
        unit=unit,
        description=description,
    )


def chart(panel_id, title, sql, kind="barchart", w=12, h=8, datasource=CH, unit="short", description="", content=None):
    return panel(
        panel_id,
        title,
        sql,
        kind,
        datasource,
        w=w,
        h=h,
        unit=unit,
        description=description,
        content=content,
    )


def note(panel_id, title, content, w=24, h=3):
    return panel(panel_id, title, kind="text", w=w, h=h, content=content)


def place_panels(panels):
    x = 0
    y = 0
    row_height = 0
    for current in panels:
        pos = current["gridPos"]
        if x + pos["w"] > 24:
            x = 0
            y += row_height
            row_height = 0
        pos["x"] = x
        pos["y"] = y
        x += pos["w"]
        row_height = max(row_height, pos["h"])


def dashboard(title, uid, description, panels, algorithm_filter=False):
    place_panels(panels)
    return {
        "annotations": {
            "list": [
                {
                    "builtIn": 1,
                    "datasource": {"type": "grafana", "uid": "-- Grafana --"},
                    "enable": True,
                    "hide": True,
                    "iconColor": "rgba(0,211,255,1)",
                    "name": "Annotations & Alerts",
                    "type": "dashboard",
                }
            ]
        },
        "description": description,
        "editable": True,
        "fiscalYearStartMonth": 0,
        "graphTooltip": 1,
        "id": None,
        "links": [
            {
                "asDropdown": True,
                "icon": "dashboard",
                "includeVars": True,
                "keepTime": True,
                "tags": ["crime-analytics"],
                "title": "All Crime Analytics Dashboards",
                "type": "dashboards",
            }
        ],
        "liveNow": False,
        "panels": panels,
        "refresh": "1h",
        "schemaVersion": 39,
        "tags": ["crime-analytics", "chicago", "public-safety"],
        "templating": {"list": template_variables(algorithm_filter)},
        "time": {
            "from": "2024-01-01T00:00:00.000Z",
            "to": "2026-01-01T00:00:00.000Z",
        },
        "timepicker": {},
        "timezone": "America/Chicago",
        "title": title,
        "uid": uid,
        "version": 1,
        "weekStart": "monday",
    }


def filtered(where=ALL_FILTERS):
    return f"WHERE $__timeFilter(event_time) {where}"


def definitions():
    common = filtered()
    result = []

    executive = [
        stat(1, "Reported incidents", f"SELECT count() AS Value FROM {INCIDENTS} {common}"),
        stat(2, "Arrest rate", f"SELECT round(100.0*sum(arrested)/count(),1) AS Value FROM {INCIDENTS} {common}", "percent"),
        stat(3, "Domestic incident share", f"SELECT round(100.0*sum(domestic)/count(),1) AS Value FROM {INCIDENTS} {common}", "percent"),
        stat(4, "Night-time incident share", f"SELECT round(100.0*sum(is_night)/count(),1) AS Value FROM {INCIDENTS} {common}", "percent"),
        chart(5, "Monthly incident volume", f"SELECT toStartOfMonth(event_time) AS time,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY time ORDER BY time", "timeseries", 16, 9),
        chart(6, "Top crime types", f"SELECT crime_type AS `Crime type`,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY crime_type ORDER BY Incidents DESC LIMIT 10", "barchart", 8, 9),
        chart(7, "Incident volume by district", f"SELECT concat('District ',district) AS District,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY district ORDER BY Incidents DESC LIMIT 12", "barchart", 12, 8),
        chart(8, "Location group", f"SELECT location_group AS `Location group`,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY location_group ORDER BY Incidents DESC", "barchart", 12, 8),
        note(9, "Interpretation", "Counts reflect reported incidents, not population-adjusted risk. Arrest, domestic, and night-time values are descriptive shares, not severity measures. The source covers 2024–2025."),
    ]
    result.append(
        (
            "Executive Crime Overview",
            "chicago-crime-overview",
            "Executive overview of curated Chicago incident records, 2024–2025.",
            executive,
            False,
        )
    )

    crime_type = [
        stat(1, "Crime categories", f"SELECT uniqExact(crime_type) AS Value FROM {INCIDENTS} {common}"),
        stat(2, "Descriptions", f"SELECT uniqExact(description) AS Value FROM {INCIDENTS} {common}"),
        chart(3, "Incident volume by crime type", f"SELECT crime_type AS `Crime type`,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY crime_type ORDER BY Incidents DESC LIMIT 20", "barchart", 12, 10),
        chart(4, "Offense category groups", f"SELECT crime_category_group AS `Category group`,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY crime_category_group ORDER BY Incidents DESC", "barchart", 12, 10),
        chart(5, "Monthly trend for leading types", f"SELECT toStartOfMonth(event_time) AS time,crime_type AS metric,count() AS Incidents FROM {INCIDENTS} {common} AND crime_type IN (SELECT crime_type FROM {INCIDENTS} GROUP BY crime_type ORDER BY count() DESC LIMIT 5) GROUP BY time,metric ORDER BY time", "timeseries", 12, 9),
        chart(6, "Primary type and description", f"SELECT crime_type AS `Crime type`,description AS Description,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY crime_type,description ORDER BY Incidents DESC LIMIT 30", "table", 12, 9),
    ]
    result.append(("Crime Type Analytics", "crime-type-analytics", "Crime type, description, and heuristic crime-category analysis.", crime_type, False))

    geography = [
        stat(1, "Districts", f"SELECT uniqExact(district) AS Value FROM {INCIDENTS} {common}"),
        stat(2, "Records missing coordinates", f"SELECT countIf(isNull(latitude) OR isNull(longitude)) AS Value FROM {INCIDENTS} {common}"),
        chart(3, "Reported incident locations (0.02° bands)", f"SELECT round(latitude,2) AS latitude,round(longitude,2) AS longitude,count() AS Incidents FROM {INCIDENTS} {common} AND isNotNull(latitude) AND isNotNull(longitude) GROUP BY latitude,longitude", "geomap", 14, 12, description="Coordinate bands aggregate incidents; locations are approximate and missing coordinates are excluded."),
        chart(4, "Incident volume by district", f"SELECT concat('District ',district) AS District,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY district ORDER BY Incidents DESC", "barchart", 10, 12),
        chart(5, "Community area volume", f"SELECT toString(community_area) AS `Community area`,count() AS Incidents FROM {INCIDENTS} {common} AND isNotNull(community_area) GROUP BY community_area ORDER BY Incidents DESC LIMIT 25", "barchart", 12, 9),
        chart(6, "District and community-area counts", f"SELECT district,community_area,count() AS Incidents FROM {INCIDENTS} {common} AND isNotNull(community_area) GROUP BY district,community_area ORDER BY Incidents DESC LIMIT 100", "table", 12, 9),
        note(7, "Geographic limits", "Coordinates are rounded to approximately 0.01–0.02 degrees to protect location precision. No population denominator is available; volume is not a neighborhood risk rate."),
    ]
    result.append(("Geographic Analytics", "geographic-analytics", "Geographic aggregation by district, community area, and coordinate band.", geography, False))

    temporal = [
        chart(1, "Monthly incident trend", f"SELECT toStartOfMonth(event_time) AS time,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY time ORDER BY time", "timeseries", 16, 9),
        chart(2, "Incidents by hour", f"SELECT toString(hour) AS Hour,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY hour ORDER BY hour", "barchart", 8, 9),
        chart(3, "Day-of-week pattern", f"SELECT multiIf(weekday=0,'Monday',weekday=1,'Tuesday',weekday=2,'Wednesday',weekday=3,'Thursday',weekday=4,'Friday',weekday=5,'Saturday','Sunday') AS Day,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY weekday ORDER BY weekday", "barchart", 12, 9),
        chart(4, "Time-band distribution", f"SELECT time_band AS `Time band`,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY time_band ORDER BY Incidents DESC", "barchart", 12, 9),
        chart(5, "Month by time band", f"SELECT toMonth(event_time) AS Month,time_band AS `Time band`,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY Month,time_band ORDER BY Month,time_band", "table", 12, 9),
    ]
    result.append(("Temporal Analytics", "temporal-analytics", "Incident volume over calendar time, weekday, hour, and derived time bands.", temporal, False))

    arrest_domestic = [
        stat(1, "Recorded arrests", f"SELECT sum(arrested) AS Value FROM {INCIDENTS} {common}"),
        stat(2, "Arrest rate", f"SELECT round(100.0*sum(arrested)/count(),1) AS Value FROM {INCIDENTS} {common}", "percent"),
        stat(3, "Domestic incidents", f"SELECT sum(domestic) AS Value FROM {INCIDENTS} {common}"),
        stat(4, "Domestic incident share", f"SELECT round(100.0*sum(domestic)/count(),1) AS Value FROM {INCIDENTS} {common}", "percent"),
        chart(5, "Recorded arrest share by crime type", f"SELECT crime_type AS `Crime type`,round(100.0*sum(arrested)/count(),1) AS `Arrest rate (%)`,count() AS incident_count FROM {INCIDENTS} {common} GROUP BY crime_type HAVING count()>=100 ORDER BY incident_count DESC LIMIT 20", "table", 12, 10),
        chart(6, "Domestic and non-domestic counts", f"SELECT if(domestic=1,'Domestic','Non-domestic') AS `Domestic flag`,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY domestic ORDER BY domestic", "barchart", 12, 10),
        chart(7, "Arrest rate by month", f"SELECT toStartOfMonth(event_time) AS time,round(100.0*sum(arrested)/count(),1) AS `Arrest rate (%)` FROM {INCIDENTS} {common} GROUP BY time ORDER BY time", "timeseries", 12, 9, unit="percent"),
        chart(8, "Domestic incident share by time band", f"SELECT time_band AS `Time band`,round(100.0*sum(domestic)/count(),1) AS `Domestic share (%)` FROM {INCIDENTS} {common} GROUP BY time_band ORDER BY time_band", "barchart", 12, 9, unit="percent"),
        note(9, "Interpretation", "Arrest and domestic are source-recorded flags. These associations do not describe individual risk or causality."),
    ]
    result.append(("Arrest and Domestic Analytics", "arrest-domestic-analytics", "Descriptive measures of recorded arrest and domestic incident indicators.", arrest_domestic, False))

    location = [
        stat(1, "Location descriptions", f"SELECT uniqExact(location_description) AS Value FROM {INCIDENTS} {common}"),
        chart(2, "Most common reported locations", f"SELECT location_description AS `Location description`,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY location_description ORDER BY Incidents DESC LIMIT 25", "barchart", 12, 11),
        chart(3, "Derived location groups", f"SELECT location_group AS `Location group`,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY location_group ORDER BY Incidents DESC", "barchart", 12, 11),
        chart(4, "Crime type by location description", f"SELECT crime_type AS `Crime type`,location_description AS `Location description`,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY crime_type,location_description ORDER BY Incidents DESC LIMIT 50", "table", 12, 10),
        chart(5, "Monthly incidents at leading locations", f"SELECT toStartOfMonth(event_time) AS time,location_description AS metric,count() AS Incidents FROM {INCIDENTS} {common} AND location_description IN (SELECT location_description FROM {INCIDENTS} GROUP BY location_description ORDER BY count() DESC LIMIT 5) GROUP BY time,metric ORDER BY time", "timeseries", 12, 10),
    ]
    result.append(("Location Description Analytics", "location-description-analytics", "Source location labels and curated location-group summaries.", location, False))

    preprocessing = [
        stat(1, "Original rows", "SELECT metric_value AS Value FROM crime_analytics.preprocessing_summary WHERE metric_name='original_rows'"),
        stat(2, "Original columns", "SELECT metric_value AS Value FROM crime_analytics.preprocessing_summary WHERE metric_name='original_columns'"),
        stat(3, "Missing source cells", "SELECT metric_value AS Value FROM crime_analytics.preprocessing_summary WHERE metric_name='total_missing_cells'"),
        stat(4, "Exact duplicate rows", "SELECT metric_value AS Value FROM crime_analytics.preprocessing_summary WHERE metric_name='exact_duplicates'"),
        stat(5, "Invalid timestamps", "SELECT metric_value AS Value FROM crime_analytics.preprocessing_summary WHERE metric_name='date_parse_errors'"),
        stat(6, "Rows retained", "SELECT metric_value AS Value FROM crime_analytics.preprocessing_summary WHERE metric_name='records_retained'"),
        stat(7, "Repeated case-number rows", "SELECT metric_value AS Value FROM crime_analytics.preprocessing_summary WHERE metric_name='logical_case_number_duplicates'"),
        stat(8, "Rows missing coordinates", "SELECT metric_value AS Value FROM crime_analytics.preprocessing_summary WHERE metric_name='missing_geographic_values'"),
        chart(9, "Missing percentage by source column", "SELECT column_name AS Column,missing_percent AS `Missing percent` FROM crime_analytics.preprocessing_profile ORDER BY missing_percent DESC LIMIT 22", "barchart", 12, 10, unit="percent"),
        chart(10, "Source profile: types, missing and uniques", "SELECT column_name AS Column,data_type AS `Data type`,missing_count AS Missing,round(missing_percent,4) AS `Missing (%)`,unique_count AS Unique FROM crime_analytics.preprocessing_profile ORDER BY missing_count DESC", "table", 12, 10),
        chart(11, "Preprocessing pipeline record counts", "SELECT stage_order AS Step,stage AS Stage,input_rows AS `Input rows`,output_rows AS `Output rows`,removed_rows AS `Rows removed`,status AS Status FROM crime_analytics.preprocessing_pipeline ORDER BY stage_order", "table", 24, 9),
        chart(12, "Derived attribute distributions", "SELECT attribute AS Attribute,category AS Category,record_count AS Records FROM crime_analytics.preprocessing_feature_distribution WHERE attribute IN ('Hour','DayOfWeek','Month','IsWeekend','TimeBand','CrimeCategoryGroup','LocationGroup','ArrestFlag','DomesticFlag','CommunityAreaBand','IsNightIncident','IncidentDensityBand') ORDER BY attribute,record_count DESC LIMIT 250", "table", 24, 12),
        note(13, "Cleaning and feature decisions", "Source scope is calendar years 2024–2025. Exact duplicate rows are removed; repeated case numbers are counted and retained because they are not proof of duplicate incidents. Missing coordinates and labels are preserved and flagged; no coordinates are imputed. Arrest/Domestic nulls become false in derived flags. Night is 22:00–04:59. Crime/location groups are heuristic. Density is not calculated because population denominators are unavailable."),
    ]
    result.append(("Data Preprocessing and Quality", "data-preprocessing-quality", "Measured source profile, cleaning audit, transformation stages, and derived-feature distributions.", preprocessing, False))

    warehouse = [
        stat(1, "PostgreSQL fact rows", "SELECT count(*) AS Value FROM dw.factcrimeincident", datasource=PG),
        stat(2, "Dimension rows", "SELECT (SELECT count(*) FROM dw.dimdate)+(SELECT count(*) FROM dw.dimtime)+(SELECT count(*) FROM dw.dimcrimetype)+(SELECT count(*) FROM dw.dimlocation)+(SELECT count(*) FROM dw.dimincidentcontext) AS Value", datasource=PG),
        stat(3, "Initial-load fact rows", "SELECT count(*) AS Value FROM dw.factcrimeincident WHERE batch_id LIKE 'INITIAL%' OR batch_id LIKE 'INITIAL_LOAD%' ", datasource=PG),
        stat(4, "Incremental-load fact rows", "SELECT count(*) AS Value FROM dw.factcrimeincident WHERE batch_id LIKE 'INCREMENTAL%' ", datasource=PG),
        chart(5, "Star-schema table counts (PostgreSQL)", "SELECT 'dw.dimdate' AS table_name,count(*)::bigint AS records FROM dw.dimdate UNION ALL SELECT 'dw.dimtime',count(*) FROM dw.dimtime UNION ALL SELECT 'dw.dimcrimetype',count(*) FROM dw.dimcrimetype UNION ALL SELECT 'dw.dimlocation',count(*) FROM dw.dimlocation UNION ALL SELECT 'dw.dimincidentcontext',count(*) FROM dw.dimincidentcontext UNION ALL SELECT 'dw.factcrimeincident',count(*) FROM dw.factcrimeincident UNION ALL SELECT 'dw.factareadailypublicsafety',count(*) FROM dw.factareadailypublicsafety ORDER BY table_name", "table", 12, 10, PG),
        chart(6, "Star schema relationship and measures", None, "text", w=12, h=10, content=STAR_SCHEMA),
        chart(7, "Snowflake schema tables and counts (ClickHouse views)", "SELECT 'DimDate' AS table_name,count() AS records FROM crime_analytics.snowflake_dim_date UNION ALL SELECT 'DimMonth',count() FROM crime_analytics.snowflake_dim_month UNION ALL SELECT 'DimYear',count() FROM crime_analytics.snowflake_dim_year UNION ALL SELECT 'DimTime',count() FROM crime_analytics.dim_time UNION ALL SELECT 'DimCrimeCategory',count() FROM crime_analytics.snowflake_dim_crime_category UNION ALL SELECT 'DimCrimeType',count() FROM crime_analytics.snowflake_dim_crime_type UNION ALL SELECT 'DimCrimeDescription',count() FROM crime_analytics.snowflake_dim_crime_description UNION ALL SELECT 'DimDistrict',count() FROM crime_analytics.snowflake_dim_district UNION ALL SELECT 'DimBeat',count() FROM crime_analytics.snowflake_dim_beat UNION ALL SELECT 'DimCommunityArea',count() FROM crime_analytics.snowflake_dim_community_area UNION ALL SELECT 'DimGeography',count() FROM crime_analytics.snowflake_dim_geography UNION ALL SELECT 'DimLocationType',count() FROM crime_analytics.snowflake_dim_location_type UNION ALL SELECT 'FactCrimeSnowflake',count() FROM crime_analytics.fact_crime_snowflake", "table", 12, 10),
        chart(8, "Snowflake relationships and hierarchies", None, "text", w=12, h=10, content=SNOWFLAKE_SCHEMA),
        chart(9, "Fact constellation counts (ClickHouse views)", "SELECT 'FactCrimeIncident' AS table_name,count() AS records FROM crime_analytics.fact_crime_incident UNION ALL SELECT 'FactAreaDailyPublicSafety',count() FROM crime_analytics.fact_area_daily_public_safety", "table", 12, 8),
        chart(10, "Fact constellation shared dimensions and measures", None, "text", w=12, h=8, content=CONSTELLATION_SCHEMA),
        chart(11, "Initial and incremental load batches", "SELECT batch_id,count(*) AS records,min(load_timestamp) AS first_recorded,max(load_timestamp) AS last_recorded FROM dw.factcrimeincident GROUP BY batch_id ORDER BY batch_id", "table", 12, 9, PG),
        chart(12, "Reconciliation, referential integrity and ETL log status", "SELECT metric_name AS Metric,dimension_value AS Detail,metric_value AS Value,status AS Status,detail AS Explanation FROM crime_analytics.warehouse_monitoring WHERE metric_name IN ('source_to_fact_delta','stage_to_fact_delta','orphaned_foreign_keys','etl_execution_duration_seconds') ORDER BY metric_name,dimension_value", "table", 12, 9),
        chart(13, "Central PostgreSQL versus Citus status and measured query time", "SELECT metric_name AS Metric,dimension_value AS Dimension,metric_value AS Value,status AS Status,detail AS Detail FROM crime_analytics.warehouse_monitoring WHERE metric_name IN ('postgres_aggregation_duration_ms','citus_aggregation_duration_ms','citus_extension_present') ORDER BY metric_name", "table", 12, 9),
        chart(14, "Volume distribution by district (not shard distribution)", "SELECT dimension_value AS District,metric_value AS Records FROM crime_analytics.warehouse_monitoring WHERE metric_name='fact_rows_by_district' ORDER BY metric_value DESC", "barchart", 12, 9),
        chart(15, "District volume skew indicators", "SELECT metric_name AS Metric,metric_value AS Value,status AS Status,detail AS Interpretation FROM crime_analytics.warehouse_monitoring WHERE metric_name IN ('district_volume_max_to_mean','district_volume_coefficient_of_variation')", "table", 12, 8),
        note(16, "Warehouse notes", "The PostgreSQL star schema counts come from the active dw schema. Snowflake and constellation counts come from actual ClickHouse views over the curated incident table. Citus is reported as unavailable when its extension is absent; ETL elapsed duration is reported as not recorded when no start/end audit exists. A zero FK orphan count is measured from joins against all five dimensions."),
    ]
    result.append(("Data Warehouse Architecture and Performance", "data-warehouse-architecture", "Star, snowflake, and fact-constellation views with live PostgreSQL warehouse counts and measured monitoring status.", warehouse, False))

    association_filter = """
 AND ('$algorithm' = 'All' OR algorithm = '$algorithm')
 AND ('$crime_type' = 'All' OR crime_type_filter IN ('All','$crime_type') OR position(antecedent,concat('Crime:','$crime_type')) > 0 OR position(consequent,concat('Crime:','$crime_type')) > 0)
 AND ('$district' = 'All' OR district_filter IN ('All','$district') OR position(antecedent,concat('District:','$district')) > 0 OR position(consequent,concat('District:','$district')) > 0)
 AND ('$time_band' = 'All' OR time_band_filter IN ('All','$time_band') OR position(antecedent,concat('Time:','$time_band')) > 0 OR position(consequent,concat('Time:','$time_band')) > 0)
"""
    association = [
        stat(1, "Qualifying association rules", "SELECT count() AS Value FROM crime_analytics.association_rules"),
        stat(2, "Frequent itemsets", "SELECT sum(frequent_itemsets) AS Value FROM crime_analytics.association_run_metrics"),
        stat(3, "Algorithms evaluated", "SELECT uniqExact(algorithm) AS Value FROM crime_analytics.association_run_metrics"),
        stat(4, "Minimum support", "SELECT min(min_support) AS Value FROM crime_analytics.association_run_metrics", "percentunit"),
        chart(5, "Top 10 rules (support >= 1%)", f"SELECT rule_id AS `Rule ID`,antecedent AS Antecedent,consequent AS Consequent,round(support,4) AS Support,round(confidence,4) AS Confidence,round(lift,3) AS Lift,algorithm AS Algorithm,interpretation AS Interpretation FROM crime_analytics.association_rules WHERE support>=0.01 {association_filter} ORDER BY support DESC,confidence DESC LIMIT 10", "table", 24, 10),
        chart(6, "Top 20 rules", f"SELECT rule_id AS `Rule ID`,antecedent AS Antecedent,consequent AS Consequent,round(support,4) AS Support,round(confidence,4) AS Confidence,round(lift,3) AS Lift,algorithm AS Algorithm FROM crime_analytics.association_rules WHERE support>=0.01 {association_filter} ORDER BY support DESC,confidence DESC LIMIT 20", "table", 24, 10),
        chart(7, "Apriori versus FP-Growth", "SELECT algorithm AS Algorithm,execution_seconds AS `Execution seconds`,frequent_itemsets AS `Frequent itemsets`,rules_discovered AS Rules,memory_mb AS `Memory MB`,min_support AS `Minimum support`,min_confidence AS `Minimum confidence` FROM crime_analytics.association_run_metrics ORDER BY algorithm", "table", 12, 8),
        chart(8, "Support distribution", f"SELECT round(support,2) AS Support,count() AS Rules FROM crime_analytics.association_rules WHERE support>=0.01 {association_filter} GROUP BY Support ORDER BY Support", "barchart", 12, 8),
        chart(9, "Confidence distribution", f"SELECT round(confidence,2) AS Confidence,count() AS Rules FROM crime_analytics.association_rules WHERE support>=0.01 {association_filter} GROUP BY Confidence ORDER BY Confidence", "barchart", 12, 8),
        chart(10, "Lift distribution", f"SELECT round(lift,2) AS Lift,count() AS Rules FROM crime_analytics.association_rules WHERE support>=0.01 {association_filter} GROUP BY Lift ORDER BY Lift", "barchart", 12, 8),
        chart(11, "Crime type and location combinations", f"SELECT crime_type AS `Crime type`,location_description AS `Location description`,count() AS Incidents FROM {INCIDENTS} WHERE $__timeFilter(event_time) AND ('$crime_type'='All' OR crime_type='$crime_type') AND ('$district'='All' OR district='$district') AND ('$time_band'='All' OR time_band='$time_band') GROUP BY crime_type,location_description ORDER BY Incidents DESC LIMIT 30", "table", 12, 9),
        chart(12, "Crime type and time-band combinations", f"SELECT crime_type AS `Crime type`,time_band AS `Time band`,count() AS Incidents FROM {INCIDENTS} WHERE $__timeFilter(event_time) AND ('$crime_type'='All' OR crime_type='$crime_type') AND ('$district'='All' OR district='$district') AND ('$time_band'='All' OR time_band='$time_band') GROUP BY crime_type,time_band ORDER BY Incidents DESC LIMIT 30", "table", 12, 9),
        chart(13, "District and crime type combinations", f"SELECT district,crime_type AS `Crime type`,count() AS Incidents FROM {INCIDENTS} WHERE $__timeFilter(event_time) AND ('$crime_type'='All' OR crime_type='$crime_type') AND ('$district'='All' OR district='$district') AND ('$time_band'='All' OR time_band='$time_band') GROUP BY district,crime_type ORDER BY Incidents DESC LIMIT 30", "table", 12, 9),
        chart(14, "Weekday and weekend split (mutually exclusive)", f"SELECT if(is_weekend=1,'Weekend','Weekday') AS `Day type`,count() AS Incidents FROM {INCIDENTS} WHERE $__timeFilter(event_time) AND ('$crime_type'='All' OR crime_type='$crime_type') AND ('$district'='All' OR district='$district') AND ('$time_band'='All' OR time_band='$time_band') GROUP BY is_weekend ORDER BY is_weekend", "barchart", 12, 8),
        chart(15, "Domestic and non-domestic split", f"SELECT if(domestic=1,'Domestic','Non-domestic') AS `Domestic flag`,count() AS Incidents FROM {INCIDENTS} WHERE $__timeFilter(event_time) AND ('$crime_type'='All' OR crime_type='$crime_type') AND ('$district'='All' OR district='$district') AND ('$time_band'='All' OR time_band='$time_band') GROUP BY domestic ORDER BY domestic", "barchart", 12, 8),
        chart(16, "Frequent itemsets", "SELECT algorithm AS Algorithm,itemset_size AS Size,itemset AS Itemset,round(support,4) AS Support FROM crime_analytics.association_itemsets WHERE support>=0.01 ORDER BY support DESC LIMIT 100", "table", 24, 9),
        note(17, "Mining method", "Apriori and FP-Growth were run on the full curated dataset with support >= 1%, confidence >= 25%, and maximum itemset size 3. Rules below 1% support are excluded to avoid overstating low-support, high-lift patterns. Weekend/weekday and domestic/non-domestic are mutually exclusive categories, so they are shown as distributions, not association rules. Memory use was not measured."),
    ]
    result.append(("Association Rule Mining", "association-rule-mining", "Full-data Apriori and FP-Growth results with support, confidence, lift, and category-filterable actual incident combinations.", association, True))

    regression = [
        stat(1, "Training area-days", "SELECT max(train_rows) AS Value FROM crime_analytics.regression_metrics"),
        stat(2, "Testing area-days", "SELECT max(test_rows) AS Value FROM crime_analytics.regression_metrics"),
        stat(3, "Chronological cutoff", "SELECT toString(max(cutoff_date)) AS Value FROM crime_analytics.regression_metrics", "string"),
        chart(4, "Regression metric comparison", "SELECT model AS Model,metric AS Metric,round(value,4) AS Value,train_rows AS `Training rows`,test_rows AS `Testing rows` FROM crime_analytics.regression_metrics ORDER BY metric,model", "table", 12, 10),
        chart(5, "Best model by measured RMSE", "SELECT model AS Model,round(value,4) AS RMSE FROM crime_analytics.regression_metrics WHERE metric='RMSE' ORDER BY value LIMIT 1", "table", 12, 10),
        chart(6, "Actual and predicted daily incidents (Ridge)", f"SELECT event_date AS time,avg(actual) AS Actual,avg(predicted) AS Predicted FROM crime_analytics.regression_predictions WHERE model='Ridge' AND $__timeFilter(event_date) AND ('$district'='All' OR district='$district') GROUP BY time ORDER BY time", "timeseries", 16, 10),
        chart(7, "Ridge prediction residual distribution", "SELECT round(residual,0) AS `Residual (incidents)`,count() AS `Area-days` FROM crime_analytics.regression_predictions WHERE model='Ridge' GROUP BY round(residual,0) ORDER BY 1", "barchart", 8, 10),
        chart(8, "Feature coefficient comparison", "SELECT model AS Model,feature AS Feature,round(coefficient,4) AS Coefficient FROM crime_analytics.regression_coefficients WHERE feature!='intercept' ORDER BY abs(coefficient) DESC LIMIT 60", "table", 12, 10),
        chart(9, "R² by model", "SELECT model AS Model,value AS `R²` FROM crime_analytics.regression_metrics WHERE metric='R2' ORDER BY value DESC", "barchart", 12, 8),
        chart(10, "Prediction error by district", f"SELECT district AS District,avg(abs(residual)) AS mean_abs_error FROM crime_analytics.regression_predictions WHERE model='Ridge' AND $__timeFilter(event_date) AND ('$district'='All' OR district='$district') GROUP BY district ORDER BY mean_abs_error DESC", "barchart", 12, 9),
        note(11, "Model design", "Target: daily incident count per police district (area). A chronological 80/20 split uses the first 80% of dates for training and later dates for testing. Features include area, weekday, month, weekend, previous-day count, and previous-week average. Lag features are shifted within district to avoid future leakage. Predictions are clipped at zero because incident counts cannot be negative."),
    ]
    result.append(("Regression Analysis – Three Models", "regression-three-models", "Measured chronological holdout results for simple linear, multiple linear, and Ridge regression on daily district counts.", regression, False))

    tree = [
        stat(1, "Training records", "SELECT max(train_rows) AS Value FROM crime_analytics.decision_tree_metrics WHERE configuration='Baseline depth 8'"),
        stat(2, "Testing records", "SELECT max(test_rows) AS Value FROM crime_analytics.decision_tree_metrics WHERE configuration='Baseline depth 8'"),
        stat(3, "Accuracy", "SELECT value AS Value FROM crime_analytics.decision_tree_metrics WHERE configuration='Baseline depth 8' AND metric='Accuracy'", "percentunit"),
        stat(4, "Precision", "SELECT value AS Value FROM crime_analytics.decision_tree_metrics WHERE configuration='Baseline depth 8' AND metric='Precision'", "percentunit"),
        stat(5, "Recall", "SELECT value AS Value FROM crime_analytics.decision_tree_metrics WHERE configuration='Baseline depth 8' AND metric='Recall'", "percentunit"),
        stat(6, "F1 score", "SELECT value AS Value FROM crime_analytics.decision_tree_metrics WHERE configuration='Baseline depth 8' AND metric='F1'", "percentunit"),
        stat(7, "ROC-AUC", "SELECT value AS Value FROM crime_analytics.decision_tree_metrics WHERE configuration='Baseline depth 8' AND metric='ROC-AUC'", "percentunit"),
        chart(8, "Model configuration comparison", "SELECT configuration AS Configuration,max_depth AS `Max depth`,min_samples_split AS `Min samples split`,min_samples_leaf AS `Min samples leaf`,metric AS Metric,round(value,4) AS Value FROM crime_analytics.decision_tree_metrics ORDER BY configuration,metric", "table", 12, 9),
        chart(9, "Confusion matrix counts", "SELECT actual_label AS `Actual`,predicted_label AS `Predicted`,record_count AS Records FROM crime_analytics.decision_tree_confusion ORDER BY actual_label,predicted_label", "table", 12, 9),
        chart(10, "Feature importance", "SELECT feature AS Feature,importance AS Importance FROM crime_analytics.decision_tree_feature_importance ORDER BY importance DESC LIMIT 25", "barchart", 12, 10),
        chart(11, "Actual versus predicted outcomes by day", f"SELECT event_date AS time,sum(actual) AS `Actual arrests`,sum(predicted) AS `Predicted arrests` FROM crime_analytics.decision_tree_predictions p INNER JOIN {INCIDENTS} i USING(source_id) WHERE $__timeFilter(event_date) AND ('$crime_type'='All' OR p.crime_type='$crime_type') AND ('$district'='All' OR p.district='$district') AND ('$time_band'='All' OR i.time_band='$time_band') GROUP BY time ORDER BY time", "timeseries", 12, 10),
        chart(12, "Classification report", "SELECT class_label AS Class,round(precision,4) AS Precision,round(recall,4) AS Recall,round(f1_score,4) AS `F1 score`,support AS Support FROM crime_analytics.decision_tree_report ORDER BY class_label", "table", 12, 8),
        chart(13, "Arrest versus non-arrest distribution", "SELECT actual_label AS Outcome,record_count AS Records FROM (SELECT if(actual=1,'Arrest','No arrest') AS actual_label,count() AS record_count FROM crime_analytics.decision_tree_predictions GROUP BY actual) ORDER BY Outcome", "barchart", 12, 8),
        chart(14, "Trained tree node structure", "SELECT node_id AS Node,parent_node AS Parent,depth AS Depth,split_feature AS `Split feature`,round(threshold,3) AS Threshold,left_child AS Left,right_child AS Right,samples AS Samples,round(gini,4) AS Gini,predicted_class AS `Predicted class` FROM crime_analytics.decision_tree_nodes ORDER BY node_id", "table", 24, 12),
        chart(15, "Three actual decision paths", "SELECT path_id AS `Path ID`,actual_label AS `Actual outcome`,predicted_label AS `Predicted outcome`,round(arrest_probability,4) AS `Arrest probability`,explanation AS `Decision path` FROM crime_analytics.decision_tree_paths ORDER BY path_id", "table", 24, 8),
        note(16, "Educational-use limitation", "This model classifies the recorded arrest flag from non-sensitive context available at incident time. The chronological test set is later than training data. It is not an individual-level prediction or operational policing tool. The input excludes the target arrest flag and other post-outcome fields."),
    ]
    result.append(("Decision Tree Classification", "decision-tree-classification", "Chronologically evaluated DecisionTreeClassifier for recorded arrest outcomes, with actual test predictions, configuration comparisons, tree nodes, and paths.", tree, False))

    realtime = [
        stat(1, "Latest source event time", f"SELECT toString(max(event_time)) AS Value FROM {INCIDENTS}", "string"),
        stat(2, "Days since latest source event", f"SELECT dateDiff('day',max(event_time),now()) AS Value FROM {INCIDENTS}"),
        stat(3, "Incident records available", f"SELECT count() AS Value FROM {INCIDENTS}"),
        chart(4, "Historical event-time volume (15-minute bins)", f"SELECT toStartOfInterval(event_time,INTERVAL 15 MINUTE) AS time,count() AS Incidents FROM {INCIDENTS} WHERE $__timeFilter(event_time) AND ('$crime_type'='All' OR crime_type='$crime_type') AND ('$district'='All' OR district='$district') AND ('$time_band'='All' OR time_band='$time_band') GROUP BY time ORDER BY time", "timeseries", 16, 10),
        chart(5, "Activity by hour", f"SELECT toString(hour) AS Hour,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY hour ORDER BY hour", "barchart", 8, 10),
        chart(6, "Latest records in selected range", f"SELECT event_time AS `Event time`,district AS District,crime_type AS `Crime type`,location_description AS Location,arrested AS Arrest,domestic AS Domestic FROM {INCIDENTS} {common} ORDER BY event_time DESC LIMIT 100", "table", 24, 10),
        note(7, "Streaming status", "The included Kafka producer is a historical replay simulator, not a live source. This dashboard plots the stored incident event timestamps; it does not represent live arrivals or real-time incident alerts. Use the latest source timestamp above to assess data freshness."),
    ]
    result.append(("Real-Time Crime Monitoring", "real-time-crime-monitoring", "Historical event-time monitor with explicit freshness and non-live source disclosure.", realtime, False))

    findings = [
        stat(1, "Curated incidents", "SELECT count() AS Value FROM crime_analytics.incidents"),
        stat(2, "Exact duplicates removed", "SELECT metric_value AS Value FROM crime_analytics.preprocessing_summary WHERE metric_name='exact_duplicates'"),
        chart(3, "Ten evidence-led findings", "SELECT finding_order AS `#`,finding AS Finding,value AS Value,detail AS Interpretation FROM crime_analytics.analytical_findings ORDER BY finding_order", "table", 24, 12),
        chart(4, "Top crime types", f"SELECT crime_type AS `Crime type`,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY crime_type ORDER BY Incidents DESC LIMIT 5", "barchart", 12, 9),
        chart(5, "Top districts", f"SELECT district AS District,count() AS Incidents FROM {INCIDENTS} {common} GROUP BY district ORDER BY Incidents DESC LIMIT 5", "barchart", 12, 9),
        note(6, "Evidence policy", "All values in this findings table are calculated from the loaded source or curation audit. Counts are descriptive and are not population-adjusted crime rates."),
    ]
    result.append(("Ten Mandatory Analytical Findings", "ten-analytical-findings", "Evidence-led findings calculated from actual incident records and preprocessing audits.", findings, False))
    return result


def save_and_publish(args):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    dashboards = definitions()
    auth = None
    if args.publish:
        url = os.getenv("GRAFANA_URL", "http://127.0.0.1:3000").rstrip("/")
        username = os.getenv("GRAFANA_USER", "admin")
        password = os.getenv("GRAFANA_PASSWORD")
        if not password:
            raise RuntimeError("Set GRAFANA_PASSWORD to publish dashboards.")
        import base64

        encoded = base64.b64encode(f"{username}:{password}".encode()).decode()
        auth = {"Authorization": f"Basic {encoded}"}
    for title, uid, description, panels, algorithm_filter in dashboards:
        if uid == "chicago-crime-overview":
            print(
                "Skipped reserved UID chicago-crime-overview to preserve "
                "Chicago Crime Incident Overview."
            )
            continue
        model = dashboard(title, uid, description, panels, algorithm_filter)
        path = OUTPUT / f"{uid}.json"
        path.write_text(json.dumps(model, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Wrote {path.name}: {len(panels)} panels")
        if args.publish:
            body = json.dumps(
                {
                    "dashboard": model,
                    "folderId": 0,
                    "overwrite": True,
                    "message": "Publish integrated Chicago crime analytics dashboard",
                }
            ).encode()
            request = urllib.request.Request(
                f"{url}/api/dashboards/db",
                data=body,
                headers={"Content-Type": "application/json", **auth},
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    result = json.load(response)
            except urllib.error.HTTPError as error:
                detail = error.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"Grafana rejected {title}: {error.code} {detail}") from error
            print(f"Published {title}: {result.get('url')}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--publish", action="store_true", help="Also publish to the configured Grafana API.")
    args = parser.parse_args()
    save_and_publish(args)


if __name__ == "__main__":
    main()
