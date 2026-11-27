"""Build and optionally publish the standalone warehouse and mining dashboard."""

import argparse
import copy
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

import build_grafana_dashboards as shared


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "dashboards" / "grafana"
DASHBOARD_TITLE = "Chicago Crime – Data Warehousing & Data Mining Analytics"
DASHBOARD_UID = "chicago-crime-dw-dm-analytics"
INCIDENTS = shared.INCIDENTS

EVENT_FILTERS = """
 AND ('$year' = 'All' OR toString(toYear(event_time)) = '$year')
 AND ('$month' = 'All' OR toString(toMonth(event_time)) = '$month')
 AND ('$community_area' = 'All' OR toString(community_area) = '$community_area')
 AND ('$day_of_week' = 'All' OR toString(weekday) = '$day_of_week')
"""

REGRESSION_FILTERS = """
 AND ('$year' = 'All' OR toString(toYear(event_date)) = '$year')
 AND ('$month' = 'All' OR toString(toMonth(event_date)) = '$month')
 AND ('$day_of_week' = 'All' OR toString(toDayOfWeek(event_date) - 1) = '$day_of_week')
"""

TREE_FILTERS = """
 AND ('$year' = 'All' OR toString(toYear(event_date)) = '$year')
 AND ('$month' = 'All' OR toString(toMonth(event_date)) = '$month')
 AND ('$community_area' = 'All' OR toString(i.community_area) = '$community_area')
 AND ('$day_of_week' = 'All' OR toString(i.weekday) = '$day_of_week')
"""


def global_variables():
    variables = [
        shared.variable(
            "year",
            "Year",
            f"SELECT toString(year) AS __text,toString(year) AS __value FROM "
            f"(SELECT DISTINCT toYear(event_time) AS year FROM {INCIDENTS}) ORDER BY year",
        ),
        shared.variable(
            "month",
            "Month",
            f"SELECT month AS __text,toString(month_num) AS __value FROM "
            f"(SELECT DISTINCT toMonth(event_time) AS month_num,toString(toMonth(event_time)) AS month "
            f"FROM {INCIDENTS}) ORDER BY month_num",
        ),
        shared.variable(
            "district",
            "District",
            f"SELECT DISTINCT district FROM {INCIDENTS} ORDER BY district",
        ),
        shared.variable(
            "community_area",
            "Community area",
            f"SELECT DISTINCT toString(community_area) FROM {INCIDENTS} "
            "WHERE isNotNull(community_area) ORDER BY toString(community_area)",
        ),
        shared.variable(
            "crime_type",
            "Crime type",
            f"SELECT DISTINCT crime_type FROM {INCIDENTS} ORDER BY crime_type",
        ),
        shared.variable(
            "day_of_week",
            "Day of week",
            f"""SELECT day_name AS __text,toString(weekday) AS __value FROM
                (SELECT weekday,multiIf(weekday=0,'Monday',weekday=1,'Tuesday',
                 weekday=2,'Wednesday',weekday=3,'Thursday',weekday=4,'Friday',
                 weekday=5,'Saturday','Sunday') AS day_name
                 FROM {INCIDENTS} GROUP BY weekday) ORDER BY weekday""",
        ),
        shared.variable(
            "time_band",
            "Time band",
            f"SELECT DISTINCT time_band FROM {INCIDENTS} ORDER BY time_band",
        ),
        shared.variable(
            "algorithm",
            "Association algorithm",
            "SELECT DISTINCT algorithm FROM crime_analytics.association_run_metrics ORDER BY algorithm",
        ),
    ]
    return variables


def add_global_filters(sql):
    if "$year" in sql:
        return sql
    if "$__timeFilter(event_time)" in sql and INCIDENTS in sql:
        return sql.replace(
            "$__timeFilter(event_time)",
            "$__timeFilter(event_time)" + EVENT_FILTERS,
        )
    if "$__timeFilter(event_date)" in sql and "decision_tree_predictions" in sql:
        return sql.replace(
            "$__timeFilter(event_date)",
            "$__timeFilter(event_date)" + TREE_FILTERS,
        )
    if "$__timeFilter(event_date)" in sql and "regression_predictions" in sql:
        return sql.replace(
            "$__timeFilter(event_date)",
            "$__timeFilter(event_date)" + REGRESSION_FILTERS,
        )
    if "regression_predictions" in sql and "WHERE model='Ridge'" in sql:
        return sql.replace(
            "WHERE model='Ridge'",
            "WHERE model='Ridge' AND $__timeFilter(event_date)"
            + REGRESSION_FILTERS
            + " AND ('$district'='All' OR district='$district')",
        )
    return sql


def panel_set_by_uid():
    return {
        uid: copy.deepcopy(panels)
        for _, uid, _, panels, _ in shared.definitions()
        if uid
        in {
            "data-preprocessing-quality",
            "data-warehouse-architecture",
            "association-rule-mining",
            "decision-tree-classification",
        }
    }


def add_preprocessing_panels(panels):
    hour_heatmap = shared.chart(
        99,
        "Incident volume heatmap by day and hour",
        f"""SELECT toStartOfDay(event_time) AS time,toString(hour) AS metric,count() AS value
            FROM {INCIDENTS}
            WHERE $__timeFilter(event_time) {EVENT_FILTERS}
            GROUP BY time,metric ORDER BY time""",
        "heatmap",
        24,
        12,
    )
    hour_heatmap["targets"] = [
        shared.target(hour_heatmap["targets"][0]["rawSql"], query_format=0)
    ]
    hour_heatmap["options"] = {}

    arrest_pie = shared.chart(
        103,
        "Recorded arrest-flag distribution",
        f"""SELECT if(arrested=1,'Arrest','No arrest') AS Outcome,count() AS Records
            FROM {INCIDENTS}
            WHERE $__timeFilter(event_time) {EVENT_FILTERS}
            GROUP BY arrested ORDER BY arrested""",
        "piechart",
        12,
        8,
    )
    domestic_pie = shared.chart(
        104,
        "Recorded domestic-flag distribution",
        f"""SELECT if(domestic=1,'Domestic','Non-domestic') AS Outcome,count() AS Records
            FROM {INCIDENTS}
            WHERE $__timeFilter(event_time) {EVENT_FILTERS}
            GROUP BY domestic ORDER BY domestic""",
        "piechart",
        12,
        8,
    )
    for pie in (arrest_pie, domestic_pie):
        pie["options"] = {
            "displayLabels": ["name", "value", "percent"],
            "legend": {
                "displayMode": "list",
                "placement": "right",
                "showLegend": True,
            },
            "pieType": "donut",
            "reduceOptions": {
                "calcs": ["lastNotNull"],
                "fields": "",
                "values": True,
            },
            "tooltip": {"mode": "single", "sort": "desc"},
        }

    panels.extend(
        [
            hour_heatmap,
            shared.chart(
                100,
                "Records before, after, and removed",
                """SELECT 'Before cleaning' AS Stage,toUInt64(metric_value) AS Records
                   FROM crime_analytics.preprocessing_summary WHERE metric_name='records_before_cleaning'
                   UNION ALL
                   SELECT 'After cleaning',toUInt64(metric_value)
                   FROM crime_analytics.preprocessing_summary WHERE metric_name='records_after_cleaning'
                   UNION ALL
                   SELECT 'Removed',toUInt64(metric_value)
                   FROM crime_analytics.preprocessing_summary WHERE metric_name='records_removed'""",
                "barchart",
                12,
                9,
            ),
            arrest_pie,
            domestic_pie,
            shared.chart(
                101,
                "Cleaning and invalid-record summary",
                """SELECT metric_name AS Metric,metric_value AS Value,unit AS Unit,detail AS Explanation
                   FROM crime_analytics.preprocessing_summary
                   WHERE metric_name IN ('records_before_cleaning','records_after_cleaning',
                     'records_removed','logical_case_number_duplicates','exact_duplicates',
                     'date_parse_errors','outside_selected_period','missing_geographic_values',
                     'blank_categorical_values')
                   ORDER BY metric_name""",
                "table",
                12,
                9,
            ),
            shared.note(
                102,
                "Preprocessing scope",
                "All counts are measured from the source and curation outputs. Repeated case numbers are retained because they are not proof of duplicate incidents. Invalid categorical values are not separately validated against an external taxonomy; blank categories are counted. The standard Grafana date range does not recalculate these full-dataset profile statistics.",
            ),
        ]
    )
    return panels


def association_kpis():
    rule_filter = """
      AND ('$algorithm'='All' OR algorithm='$algorithm')
      AND ('$crime_type'='All' OR crime_type_filter IN ('All','$crime_type')
        OR position(antecedent,concat('Crime:','$crime_type'))>0
        OR position(consequent,concat('Crime:','$crime_type'))>0)
      AND ('$district'='All' OR district_filter IN ('All','$district')
        OR position(antecedent,concat('District:','$district'))>0
        OR position(consequent,concat('District:','$district'))>0)
      AND ('$time_band'='All' OR time_band_filter IN ('All','$time_band')
        OR position(antecedent,concat('Time:','$time_band'))>0
        OR position(consequent,concat('Time:','$time_band'))>0)
    """
    panels = [
        shared.stat(
            110,
            "Total frequent itemsets",
            "SELECT sum(frequent_itemsets) AS Value FROM crime_analytics.association_run_metrics "
            "WHERE ('$algorithm'='All' OR algorithm='$algorithm')",
        ),
        shared.stat(
            111,
            "Total qualifying rules (support >= 1%)",
            f"SELECT count() AS Value FROM crime_analytics.association_rules "
            f"WHERE support>=0.01 {rule_filter}",
        ),
        shared.stat(
            112,
            "Highest support",
            f"SELECT max(support) AS Value FROM crime_analytics.association_rules "
            f"WHERE support>=0.01 {rule_filter}",
            "percentunit",
        ),
        shared.stat(
            113,
            "Highest confidence",
            f"SELECT max(confidence) AS Value FROM crime_analytics.association_rules "
            f"WHERE support>=0.01 {rule_filter}",
            "percentunit",
        ),
        shared.stat(
            114,
            "Highest lift (support >= 1%)",
            f"SELECT max(lift) AS Value FROM crime_analytics.association_rules "
            f"WHERE support>=0.01 {rule_filter}",
        ),
        shared.stat(
            115,
            "Mining execution seconds",
            "SELECT sum(execution_seconds) AS Value FROM crime_analytics.association_run_metrics "
            "WHERE ('$algorithm'='All' OR algorithm='$algorithm')",
        ),
        shared.note(
            116,
            "Mining scope",
            "Apriori and FP-Growth were run on the full curated dataset with support >= 1%, confidence >= 25%, and maximum itemset size 3. Eclat is optional and was not run. Memory use was not measured. Rules and itemsets are stored full-run outputs; date, community-area, and weekday selections do not retrain mining.",
        ),
    ]
    return panels


def regression_model_panels(model, panel_id, include_alpha=False):
    metrics = [
        ("MAE", "MAE", "short"),
        ("MSE", "MSE", "short"),
        ("RMSE", "RMSE", "short"),
        ("R2", "R²", "percentunit"),
    ]
    panels = []
    for metric, label, unit in metrics:
        panels.append(
            shared.stat(
                panel_id,
                label,
                f"SELECT value AS Value FROM crime_analytics.regression_metrics "
                f"WHERE model='{model}' AND metric='{metric}'",
                unit,
            )
        )
        panel_id += 1
    if include_alpha:
        panels.append(
            shared.stat(
                panel_id,
                "Ridge regularization alpha",
                "SELECT max(alpha) AS Value FROM crime_analytics.regression_metrics WHERE model='Ridge'",
            )
        )
        panel_id += 1
    panels.extend(
        [
            shared.chart(
                panel_id,
                f"{model}: actual versus predicted daily incidents",
                f"""SELECT event_date AS time,avg(actual) AS Actual,avg(predicted) AS Predicted
                    FROM crime_analytics.regression_predictions
                    WHERE model='{model}' AND $__timeFilter(event_date)
                      AND ('$district'='All' OR district='$district')
                      {REGRESSION_FILTERS}
                    GROUP BY time ORDER BY time""",
                "timeseries",
                16,
                10,
            ),
            shared.chart(
                panel_id + 1,
                f"{model}: coefficients",
                f"""SELECT feature AS Feature,round(coefficient,5) AS Coefficient
                    FROM crime_analytics.regression_coefficients
                    WHERE model='{model}' ORDER BY abs(coefficient) DESC""",
                "table",
                8,
                10,
            ),
        ]
    )
    return panels


def regression_comparison_panels():
    return [
        shared.chart(
            130,
            "Regression metrics on chronological holdout",
            "SELECT model AS Model,metric AS Metric,round(value,4) AS Value,"
            "train_rows AS `Training rows`,test_rows AS `Testing rows`,"
            "cutoff_date AS `Train cutoff`,alpha AS Alpha "
            "FROM crime_analytics.regression_metrics ORDER BY metric,model",
            "table",
            24,
            10,
        ),
        shared.chart(
            131,
            "MAE comparison",
            "SELECT model AS Model,value AS MAE FROM crime_analytics.regression_metrics "
            "WHERE metric='MAE' ORDER BY value",
            "barchart",
            8,
            8,
        ),
        shared.chart(
            132,
            "RMSE comparison",
            "SELECT model AS Model,value AS RMSE FROM crime_analytics.regression_metrics "
            "WHERE metric='RMSE' ORDER BY value",
            "barchart",
            8,
            8,
        ),
        shared.chart(
            133,
            "R² comparison",
            "SELECT model AS Model,value AS R2 FROM crime_analytics.regression_metrics "
            "WHERE metric='R2' ORDER BY value DESC",
            "barchart",
            8,
            8,
        ),
        shared.chart(
            134,
            "Best measured model by RMSE",
            "SELECT model AS Model,round(value,4) AS `Test RMSE` "
            "FROM crime_analytics.regression_metrics WHERE metric='RMSE' ORDER BY value LIMIT 1",
            "table",
            12,
            7,
        ),
        shared.chart(
            135,
            "Residual distribution by model",
            f"""SELECT model AS Model,round(residual,0) AS `Residual (incidents)`,count() AS `Area-days`
                FROM crime_analytics.regression_predictions
                WHERE $__timeFilter(event_date)
                  AND ('$district'='All' OR district='$district')
                  {REGRESSION_FILTERS}
                GROUP BY model,round(residual,0) ORDER BY model,round(residual,0)""",
            "barchart",
            12,
            10,
        ),
        shared.chart(
            136,
            "Coefficient comparison",
            "SELECT model AS Model,feature AS Feature,round(coefficient,4) AS Coefficient "
            "FROM crime_analytics.regression_coefficients ORDER BY feature,model",
            "table",
            12,
            10,
        ),
        shared.note(
            137,
            "Regression evaluation",
            "The models predict daily incident counts per police district (area), not individual behaviour. Training and test splits are chronological. Date and district filters affect displayed predictions only; they do not retrain models or change the stored holdout metrics. Community area and time-band filters are not applicable to the district-day model output.",
        ),
    ]


def decision_tree_graph():
    graph = shared.panel(
        150,
        "Trained DecisionTreeClassifier structure",
        kind="nodeGraph",
        w=24,
        h=18,
        description="Actual nodes and edges from the trained depth-8 decision tree.",
    )
    graph["targets"] = [
        shared.target(
            """SELECT toString(node_id) AS id,
                      if((isNull(left_child) OR left_child<0)
                         AND (isNull(right_child) OR right_child<0),
                         concat('Leaf: ',toString(predicted_class)),
                         concat(split_feature,' <= ',toString(threshold))) AS title,
                      concat('Samples: ',toString(samples)) AS mainstat,
                      concat('Gini: ',toString(round(gini,3))) AS secondarystat
               FROM crime_analytics.decision_tree_nodes ORDER BY node_id""",
            ref_id="A",
        ),
        shared.target(
            """SELECT concat(toString(node_id),'-L') AS id,toString(node_id) AS source,
                      toString(left_child) AS target,'Left' AS mainstat
               FROM crime_analytics.decision_tree_nodes WHERE left_child>=0
               UNION ALL
               SELECT concat(toString(node_id),'-R'),toString(node_id),
                      toString(right_child),'Right'
               FROM crime_analytics.decision_tree_nodes WHERE right_child>=0""",
            ref_id="B",
        ),
    ]
    graph["options"] = {
        "nodes": {"mainStatUnit": "short", "showLabels": True},
        "edges": {"mainStatUnit": "short", "showLabels": True},
    }
    return graph


def dashboard_sections(sources):
    preprocessing = add_preprocessing_panels(sources["data-preprocessing-quality"])
    warehouse = sources["data-warehouse-architecture"]
    association = sources["association-rule-mining"] + association_kpis()

    regression_sections = [
        (
            "Regression — Model 1: Simple Linear Regression",
            regression_model_panels("Simple Linear", 120),
        ),
        (
            "Regression — Model 2: Multiple Linear Regression",
            regression_model_panels("Multiple Linear", 125),
        ),
        (
            "Regression — Model 3: Ridge Regression",
            regression_model_panels("Ridge", 140, include_alpha=True),
        ),
        ("Regression — Comparison and Diagnostics", regression_comparison_panels()),
    ]

    decision_tree = sources["decision-tree-classification"]
    decision_tree.extend(
        [
            decision_tree_graph(),
            shared.chart(
                151,
                "Confusion matrix as outcome counts",
                """SELECT concat(actual_label,' → ',predicted_label) AS Outcome,
                          record_count AS Records
                   FROM crime_analytics.decision_tree_confusion
                   ORDER BY actual_label,predicted_label""",
                "barchart",
                12,
                9,
            ),
        ]
    )

    return [
        ("Data Preprocessing and Data Quality", preprocessing),
        ("Data Warehousing: Star, Snowflake, and Fact Constellation", warehouse),
        ("Association Rule Mining: Apriori and FP-Growth", association),
        *regression_sections,
        ("Decision Tree Classification: Recorded Arrest Outcome", decision_tree),
    ]


def create_dashboard():
    sources = panel_set_by_uid()
    sections = dashboard_sections(sources)

    introduction = shared.note(
        1,
        "Filter and interpretation guide",
        "This is a new, standalone analytics dashboard. The existing Chicago Crime Incident Overview is a separate dashboard and is not modified by this builder. Date/year/month/district/community-area/crime-type/day/time filters apply to compatible incident and prediction panels. Full-run preprocessing summaries, warehouse counts, association results, and holdout metrics remain tied to their documented source runs; changing filters does not retrain models.",
        h=3,
    )

    panels = [introduction]
    next_id = 2
    y = 3
    for title, section_panels in sections:
        for current in section_panels:
            for target in current.get("targets", []):
                if target.get("rawSql"):
                    target["rawSql"] = add_global_filters(target["rawSql"])
            current["id"] = next_id
            next_id += 1
        shared.place_panels(section_panels)
        row = {
            "id": next_id,
            "type": "row",
            "title": title,
            "collapsed": True,
            "gridPos": {"x": 0, "y": y, "w": 24, "h": 1},
            "panels": section_panels,
        }
        panels.append(row)
        next_id += 1
        y += 1

    model = shared.dashboard(
        DASHBOARD_TITLE,
        DASHBOARD_UID,
        "One separate, data-backed dashboard for preprocessing, warehouse models, association mining, regression, and decision-tree classification.",
        [],
        algorithm_filter=True,
    )
    model["title"] = DASHBOARD_TITLE
    model["uid"] = DASHBOARD_UID
    model["panels"] = panels
    model["templating"]["list"] = global_variables()
    model["style"] = "dark"
    model["tags"] = [
        "crime-analytics",
        "data-warehousing",
        "data-mining",
        "college-project",
    ]
    model["time"] = {
        "from": "2024-01-01T00:00:00.000Z",
        "to": "2026-01-01T00:00:00.000Z",
    }
    return model


def send_request(url, method="GET", body=None, headers=None):
    request = urllib.request.Request(
        url,
        data=body,
        headers=headers or {},
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Grafana API returned {error.code}: {detail}") from error


def save_and_publish(args):
    OUTPUT.mkdir(parents=True, exist_ok=True)
    model = create_dashboard()
    path = OUTPUT / "chicago-crime-data-warehousing-data-mining.json"
    path.write_text(
        json.dumps(model, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {path.name}: {sum(len(row.get('panels', [])) for row in model['panels'] if row.get('type') == 'row')} section panels")

    if not args.publish:
        return

    password = os.getenv("GRAFANA_PASSWORD")
    if not password:
        raise RuntimeError("Set GRAFANA_PASSWORD to publish the new dashboard.")
    url = os.getenv("GRAFANA_URL", "http://127.0.0.1:3000").rstrip("/")
    username = os.getenv("GRAFANA_USER", "admin")
    import base64

    auth = base64.b64encode(f"{username}:{password}".encode()).decode()
    headers = {
        "Authorization": f"Basic {auth}",
        "Content-Type": "application/json",
    }
    existing = None
    try:
        existing = send_request(
            f"{url}/api/dashboards/uid/{DASHBOARD_UID}",
            headers=headers,
        )
    except RuntimeError as error:
        if "returned 404" not in str(error):
            raise

    if existing:
        if existing["dashboard"].get("title") != DASHBOARD_TITLE:
            raise RuntimeError(
                f"Refusing to overwrite dashboard UID {DASHBOARD_UID}: "
                "it belongs to a dashboard with a different title."
            )
        model["id"] = existing["dashboard"].get("id")
        model["version"] = existing["dashboard"].get("version", 0)

    payload = json.dumps(
        {
            "dashboard": model,
            "folderId": 0,
            "overwrite": existing is not None,
            "message": "Create or update standalone data warehousing and data mining dashboard",
        }
    ).encode()
    result = send_request(
        f"{url}/api/dashboards/db",
        method="POST",
        body=payload,
        headers=headers,
    )
    print(f"Published {DASHBOARD_TITLE}: {result.get('url')}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Publish only this new dashboard to the configured Grafana API.",
    )
    args = parser.parse_args()
    save_and_publish(args)


if __name__ == "__main__":
    main()
