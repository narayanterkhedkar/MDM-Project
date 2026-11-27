"""Rebuild Grafana's ClickHouse analytics from the project's curated crime data."""

import argparse
import csv
import io
import os
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import clickhouse_connect
from mlxtend.frequent_patterns import apriori, association_rules, fpgrowth
from mlxtend.preprocessing import TransactionEncoder
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier

ROOT = Path(__file__).resolve().parents[1]
DATABASE = "crime_analytics"
TABLE = f"{DATABASE}.incidents"
SUPPORT_THRESHOLD = 0.01
CONFIDENCE_THRESHOLD = 0.25
DERIVED_FEATURES = [
    "Hour",
    "DayOfWeek",
    "Month",
    "IsWeekend",
    "TimeBand",
    "CrimeCategoryGroup",
    "LocationGroup",
    "ArrestFlag",
    "DomesticFlag",
    "CommunityAreaBand",
    "IsNightIncident",
    "IncidentDensityBand",
]

INCIDENT_COLUMNS = [
    "source_id",
    "case_number",
    "event_time",
    "iucr",
    "fbi_code",
    "crime_type",
    "description",
    "district",
    "beat",
    "ward",
    "community_area",
    "location_description",
    "location_group",
    "crime_category_group",
    "hour",
    "minute",
    "weekday",
    "is_weekend",
    "time_band",
    "arrested",
    "domestic",
    "is_night",
    "latitude",
    "longitude",
]

INCIDENT_DDL = f"""
CREATE TABLE {{table}}
(
    source_id UInt64,
    case_number String,
    event_time DateTime('America/Chicago'),
    iucr LowCardinality(String),
    fbi_code LowCardinality(String),
    crime_type LowCardinality(String),
    description String,
    district LowCardinality(String),
    beat LowCardinality(String),
    ward Nullable(Int16),
    community_area Nullable(Int16),
    location_description LowCardinality(String),
    location_group LowCardinality(String),
    crime_category_group LowCardinality(String),
    hour UInt8,
    minute UInt8,
    weekday UInt8,
    is_weekend UInt8,
    time_band LowCardinality(String),
    arrested UInt8,
    domestic UInt8,
    is_night UInt8,
    latitude Nullable(Float64),
    longitude Nullable(Float64)
)
ENGINE = MergeTree
ORDER BY (event_time, district, crime_type, source_id)
"""


def create_client():
    return clickhouse_connect.get_client(
        host=os.getenv("CLICKHOUSE_HOST", "127.0.0.1"),
        port=int(os.getenv("CLICKHOUSE_PORT", "8123")),
        username=os.getenv("CLICKHOUSE_USER", "default"),
        password=os.getenv("CLICKHOUSE_PASSWORD", ""),
        database=DATABASE,
    )


def reset_table(client, name, columns, rows):
    client.command(f"TRUNCATE TABLE IF EXISTS {DATABASE}.{name}")
    if rows:
        client.insert(f"{DATABASE}.{name}", rows, column_names=columns)


def nullable_int(value):
    return None if pd.isna(value) else int(value)


def nullable_float(value):
    return None if pd.isna(value) else float(value)


def category(value):
    if pd.isna(value) or not str(value).strip():
        return "Unknown"
    return str(value).strip()


def flag(value):
    if pd.isna(value):
        return 0
    return int(str(value).strip().lower() in {"true", "1", "yes"})


def rebuild_incidents(client, curated_path):
    staging = f"{DATABASE}.incidents_staging"
    previous = f"{DATABASE}.incidents_previous"
    client.command(f"DROP TABLE IF EXISTS {staging}")
    client.command(INCIDENT_DDL.format(table=staging))
    usecols = [
        "ID",
        "Case Number",
        "Date",
        "IUCR",
        "FBI Code",
        "Primary Type",
        "Description",
        "District",
        "Beat",
        "Ward",
        "Community Area",
        "Location Description",
        "LocationGroup",
        "CrimeCategoryGroup",
        "Hour",
        "Minute",
        "DayOfWeek",
        "IsWeekend",
        "TimeBand",
        "ArrestFlag",
        "DomesticFlag",
        "IsNightIncident",
        "Latitude",
        "Longitude",
    ]
    inserted = 0
    for chunk in pd.read_csv(curated_path, usecols=usecols, chunksize=10000, low_memory=False):
        parsed_dates = pd.to_datetime(
            chunk["Date"], format="%Y-%m-%d %H:%M:%S", errors="raise"
        )
        batch = []
        fields = [
            chunk["ID"],
            chunk["Case Number"],
            parsed_dates,
            chunk["IUCR"],
            chunk["FBI Code"],
            chunk["Primary Type"],
            chunk["Description"],
            chunk["District"],
            chunk["Beat"],
            chunk["Ward"],
            chunk["Community Area"],
            chunk["Location Description"],
            chunk["LocationGroup"],
            chunk["CrimeCategoryGroup"],
            chunk["Hour"],
            chunk["Minute"],
            chunk["DayOfWeek"],
            chunk["IsWeekend"],
            chunk["TimeBand"],
            chunk["ArrestFlag"],
            chunk["DomesticFlag"],
            chunk["IsNightIncident"],
            chunk["Latitude"],
            chunk["Longitude"],
        ]
        for values in zip(*fields):
            (
                source_id,
                case_number,
                event_time,
                iucr,
                fbi_code,
                crime_type,
                description,
                district,
                beat,
                ward,
                community_area,
                location_description,
                location_group,
                crime_category_group,
                hour,
                minute,
                weekday,
                is_weekend,
                time_band,
                arrested,
                domestic,
                is_night,
                latitude,
                longitude,
            ) = values
            batch.append(
                (
                    int(source_id),
                    category(case_number),
                    event_time.to_pydatetime(),
                    category(iucr),
                    category(fbi_code),
                    category(crime_type),
                    category(description),
                    category(district),
                    category(beat),
                    nullable_int(ward),
                    nullable_int(community_area),
                    category(location_description),
                    category(location_group),
                    category(crime_category_group),
                    int(hour),
                    int(minute),
                    int(weekday),
                    flag(is_weekend),
                    category(time_band),
                    flag(arrested),
                    flag(domestic),
                    flag(is_night),
                    nullable_float(latitude),
                    nullable_float(longitude),
                )
            )
        client.insert(staging, batch, column_names=INCIDENT_COLUMNS)
        inserted += len(batch)
    staged_count = client.query(f"SELECT count() FROM {staging}").result_rows[0][0]
    if staged_count != inserted or not staged_count:
        raise RuntimeError(
            f"Incident staging reconciliation failed: inserted={inserted}, table={staged_count}"
        )
    existing = bool(int(client.command(f"EXISTS TABLE {TABLE}")))
    if existing:
        client.command(f"DROP TABLE IF EXISTS {previous}")
        client.command(
            f"EXCHANGE TABLES {TABLE} AND {staging}"
        )
        live_count = client.query(f"SELECT count() FROM {TABLE}").result_rows[0][0]
        if live_count != staged_count:
            client.command(f"EXCHANGE TABLES {TABLE} AND {staging}")
            raise RuntimeError(
                f"Incident replacement rolled back: expected {staged_count}, got {live_count}"
            )
        client.command(f"DROP TABLE {staging}")
    else:
        client.command(f"RENAME TABLE {staging} TO {TABLE}")
    return staged_count


def apply_warehouse_views(client):
    sql_path = ROOT / "sql" / "grafana_analytics.sql"
    for statement in sql_path.read_text(encoding="utf-8").split(";"):
        statement = statement.strip()
        if statement:
            client.command(statement)


def preprocessing_outputs(client, raw_path, curated_path):
    raw = pd.read_csv(raw_path, low_memory=False)
    parsed = pd.to_datetime(
        raw["Date"], format="%m/%d/%Y %I:%M:%S %p", errors="coerce"
    )
    exact_duplicates = int(raw.duplicated().sum())
    case_duplicates = int(raw["Case Number"].duplicated().sum())
    selected = parsed.dt.year.isin([2024, 2025])
    invalid_timestamps = int(parsed.isna().sum())
    period_rows = int(selected.sum())
    selected_raw = raw.loc[selected].copy()
    curated, audit = __import__("curate").curate(raw)
    curated_rows = len(curated)
    profile_rows = []
    for column in raw.columns:
        series = raw[column]
        profile_rows.append(
            (
                str(column),
                str(series.dtype),
                int(series.isna().sum()),
                float(series.isna().mean() * 100),
                int(series.nunique(dropna=True)),
                len(raw),
            )
        )
    reset_table(
        client,
        "preprocessing_profile",
        [
            "column_name",
            "data_type",
            "missing_count",
            "missing_percent",
            "unique_count",
            "row_count",
        ],
        profile_rows,
    )

    geo_missing = int(
        (
            selected_raw["Latitude"].isna()
            | selected_raw["Longitude"].isna()
        ).sum()
    )
    categorical_columns = [
        "Primary Type",
        "Description",
        "Location Description",
        "IUCR",
        "FBI Code",
    ]
    blank_categorical = int(
        selected_raw[categorical_columns]
        .apply(lambda col: col.isna() | col.astype("string").str.strip().eq(""))
        .any(axis=1)
        .sum()
    )
    summary = [
        ("original_rows", len(raw), "rows", "Rows in data/raw/source.csv"),
        ("original_columns", len(raw.columns), "columns", "Source CSV column count"),
        ("total_missing_cells", int(raw.isna().sum().sum()), "cells", "Missing values across source columns"),
        ("date_parse_errors", invalid_timestamps, "rows", "Unparseable source timestamps"),
        ("outside_selected_period", int((~selected).sum()), "rows", "Rows outside 2024–2025 or with invalid dates"),
        ("selected_period_rows", period_rows, "rows", "Rows with incident year 2024 or 2025"),
        ("exact_duplicates", exact_duplicates, "rows", "Exact source rows identified as duplicates"),
        ("logical_case_number_duplicates", case_duplicates, "rows", "Rows with a repeated case number; retained, not deduplicated"),
        ("records_before_cleaning", period_rows, "rows", "Selected-period rows before exact duplicate removal"),
        ("records_after_cleaning", curated_rows, "rows", "Curated rows after exact duplicate removal"),
        ("records_removed", period_rows - curated_rows, "rows", "Selected-period rows removed by exact duplicate handling"),
        ("records_retained", curated_rows, "rows", "Rows retained for analysis"),
        ("missing_geographic_values", geo_missing, "rows", "Selected-period rows with either coordinate missing"),
        ("blank_categorical_values", blank_categorical, "rows", "Rows with at least one blank categorical field"),
        ("derived_feature_count", len(DERIVED_FEATURES), "features", "Derived attributes listed in the preprocessing dashboard"),
        ("curated_rows", int(audit["curated_rows"]), "rows", "Rows returned by the existing curate() function"),
    ]
    reset_table(
        client,
        "preprocessing_summary",
        ["metric_name", "metric_value", "unit", "detail"],
        [(name, float(value), unit, detail) for name, value, unit, detail in summary],
    )

    stage_rows = [
        (1, "Raw Data", len(raw), len(raw), 0, "complete", "Original source CSV, unchanged."),
        (2, "Data Profiling", len(raw), len(raw), 0, "complete", "Column types, missing values, and distinct values measured from source."),
        (3, "Missing Value Analysis", len(raw), len(raw), 0, "complete", "Missing fields retained and reported; coordinates are not imputed."),
        (4, "Duplicate Removal", period_rows, period_rows - exact_duplicates, exact_duplicates, "complete", "Exact duplicates removed; repeated case numbers are flagged and retained."),
        (5, "Data Cleaning", period_rows - exact_duplicates, curated_rows, period_rows - exact_duplicates - curated_rows, "complete", "Categorical whitespace trimmed; blank values represented as missing."),
        (6, "Transformation", curated_rows, curated_rows, 0, "complete", "Incident timestamps parsed and limited to calendar years 2024–2025."),
        (7, "Feature Engineering", curated_rows, curated_rows, 0, "complete", "Temporal, categorical grouping, flag, and geographic-band features derived."),
        (8, "Curated Dataset", curated_rows, curated_rows, 0, "complete", "Curated CSV retained as the reproducible analysis source."),
    ]
    reset_table(
        client,
        "preprocessing_pipeline",
        ["stage_order", "stage", "input_rows", "output_rows", "removed_rows", "status", "description"],
        stage_rows,
    )

    distribution_rows = []
    for feature in DERIVED_FEATURES:
        series = curated[feature]
        if pd.api.types.is_numeric_dtype(series):
            values = series.fillna(-1).astype(int).astype(str)
        else:
            values = series.fillna("Unknown").astype(str)
        counts = values.value_counts(dropna=False)
        distribution_rows.extend(
            (feature, str(value), int(count)) for value, count in counts.items()
        )
    reset_table(
        client,
        "preprocessing_feature_distribution",
        ["attribute", "category", "record_count"],
        distribution_rows,
    )
    return {
        "source_rows": len(raw),
        "curated_rows": curated_rows,
        "exact_duplicates": exact_duplicates,
        "case_number_duplicate_rows": case_duplicates,
    }


def association_outputs(client):
    source = client.query_df(
        f"""SELECT crime_type, location_group, time_band, district,
                   is_weekend, domestic
            FROM {TABLE}"""
    )
    transactions = pd.DataFrame(
        {
            "crime": "Crime:" + source["crime_type"].fillna("Unknown").astype(str),
            "location": "Location:" + source["location_group"].fillna("Unknown").astype(str),
            "time": "Time:" + source["time_band"].fillna("Unknown").astype(str),
            "district": "District:" + source["district"].fillna("Unknown").astype(str),
            "day_type": np.where(source["is_weekend"].astype(bool), "DayType:Weekend", "DayType:Weekday"),
            "domestic": np.where(source["domestic"].astype(bool), "Domestic:Domestic", "Domestic:Non-domestic"),
        }
    )
    baskets = transactions.values.tolist()
    encoder = TransactionEncoder()
    encoded = pd.DataFrame(
        encoder.fit(baskets).transform(baskets), columns=encoder.columns_
    )
    del baskets, transactions, source
    runs = []
    itemset_rows = []
    rule_rows = []
    for algorithm, miner in (("Apriori", apriori), ("FP-Growth", fpgrowth)):
        started = time.perf_counter()
        miner_options = {"low_memory": True} if algorithm == "Apriori" else {}
        frequent = miner(
            encoded,
            min_support=SUPPORT_THRESHOLD,
            use_colnames=True,
            max_len=3,
            **miner_options,
        )
        if frequent.empty:
            raise RuntimeError(f"{algorithm} found no frequent itemsets at the configured threshold")
        rules = association_rules(
            frequent, metric="confidence", min_threshold=CONFIDENCE_THRESHOLD
        )
        runtime = time.perf_counter() - started
        for _, row in frequent.iterrows():
            items = tuple(sorted(str(item) for item in row["itemsets"]))
            itemset_rows.append(
                (algorithm, " & ".join(items), len(items), float(row["support"]))
            )
        rules = rules.loc[rules["support"] >= SUPPORT_THRESHOLD].copy()
        rules.sort_values(
            ["support", "confidence", "lift"], ascending=False, inplace=True
        )
        for ordinal, (_, row) in enumerate(rules.iterrows(), start=1):
            left = tuple(sorted(str(item) for item in row["antecedents"]))
            right = tuple(sorted(str(item) for item in row["consequents"]))
            combined = left + right

            def dimension(prefix):
                matches = [item[len(prefix):] for item in combined if item.startswith(prefix)]
                return matches[0] if matches else "All"

            support = float(row["support"])
            confidence = float(row["confidence"])
            lift = float(row["lift"])
            conviction = float(row["conviction"])
            if not np.isfinite(conviction):
                conviction = 1.0e12
            antecedent = " AND ".join(left)
            consequent = " AND ".join(right)
            interpretation = (
                f"When {antecedent} is observed, {consequent} occurs in "
                f"{confidence:.1%} of matching records; the rule covers "
                f"{support:.1%} of the full dataset."
            )
            rule_rows.append(
                (
                    algorithm,
                    f"{algorithm.lower().replace('-', '')}-{ordinal:06d}",
                    antecedent,
                    consequent,
                    support,
                    confidence,
                    lift,
                    conviction,
                    dimension("Crime:"),
                    dimension("District:"),
                    dimension("Time:"),
                    interpretation,
                )
            )
        runs.append(
            (
                algorithm,
                float(runtime),
                len(frequent),
                len(rules),
                SUPPORT_THRESHOLD,
                CONFIDENCE_THRESHOLD,
                None,
                datetime.now(),
            )
        )
    del encoded
    reset_table(
        client,
        "association_itemsets",
        ["algorithm", "itemset", "itemset_size", "support"],
        itemset_rows,
    )
    reset_table(
        client,
        "association_rules",
        [
            "algorithm",
            "rule_id",
            "antecedent",
            "consequent",
            "support",
            "confidence",
            "lift",
            "conviction",
            "crime_type_filter",
            "district_filter",
            "time_band_filter",
            "interpretation",
        ],
        rule_rows,
    )
    reset_table(
        client,
        "association_run_metrics",
        [
            "algorithm",
            "execution_seconds",
            "frequent_itemsets",
            "rules_discovered",
            "min_support",
            "min_confidence",
            "memory_mb",
            "run_timestamp",
        ],
        runs,
    )
    if len(rule_rows) < 10:
        raise RuntimeError(
            f"Only {len(rule_rows)} qualifying actual rules were found; review the support/confidence thresholds."
        )
    return {"rules": len(rule_rows), "itemsets": len(itemset_rows)}


def area_daily_frame(incidents):
    dates = pd.to_datetime(incidents["event_time"]).dt.date
    district = incidents["district"].fillna("Unknown").astype(str)
    counts = pd.DataFrame({"district": district, "event_date": dates})
    counts = counts.groupby(["district", "event_date"], observed=True).size()
    all_dates = pd.date_range(min(dates), max(dates), freq="D").date
    all_districts = sorted(district.unique())
    index = pd.MultiIndex.from_product(
        [all_districts, all_dates], names=["district", "event_date"]
    )
    daily = counts.reindex(index, fill_value=0).rename("actual").reset_index()
    daily["event_date"] = pd.to_datetime(daily["event_date"])
    daily.sort_values(["district", "event_date"], inplace=True)
    daily["day_of_week"] = daily["event_date"].dt.dayofweek
    daily["month"] = daily["event_date"].dt.month
    daily["is_weekend"] = (daily["day_of_week"] >= 5).astype(int)
    daily["previous_day_count"] = daily.groupby("district", observed=True)["actual"].shift(1)
    daily["previous_week_average"] = daily.groupby("district", observed=True)["actual"].transform(
        lambda values: values.shift(1).rolling(7, min_periods=1).mean()
    )
    daily.dropna(subset=["previous_day_count", "previous_week_average"], inplace=True)
    daily["previous_day_count"] = daily["previous_day_count"].astype(float)
    daily["previous_week_average"] = daily["previous_week_average"].astype(float)
    return daily


def regression_outputs(client):
    incidents = client.query_df(
        f"SELECT event_time, district FROM {TABLE} ORDER BY event_time"
    )
    daily = area_daily_frame(incidents)
    distinct_dates = np.sort(daily["event_date"].unique())
    cutoff = pd.Timestamp(distinct_dates[int(len(distinct_dates) * 0.8)]).date()
    train = daily.loc[daily["event_date"].dt.date < cutoff].copy()
    test = daily.loc[daily["event_date"].dt.date >= cutoff].copy()
    if train.empty or test.empty:
        raise RuntimeError("Chronological regression split produced an empty partition")

    numeric_features = [
        "day_of_week",
        "month",
        "is_weekend",
        "previous_day_count",
        "previous_week_average",
    ]
    model_specs = [
        ("Simple Linear", ["previous_day_count"], None),
        ("Multiple Linear", ["district"] + numeric_features, None),
        ("Ridge", ["district"] + numeric_features, 1.0),
    ]
    metric_rows = []
    prediction_rows = []
    coefficient_rows = []
    for name, features, alpha in model_specs:
        if name == "Simple Linear":
            model = LinearRegression()
            model.fit(train[features], train["actual"])
            predicted = model.predict(test[features])
            coefficient_rows.append((name, features[0], float(model.coef_[0])))
            coefficient_rows.append((name, "intercept", float(model.intercept_)))
        else:
            transformers = [
                (
                    "district",
                    OneHotEncoder(handle_unknown="ignore"),
                    ["district"],
                )
            ]
            if name == "Ridge":
                transformers.append(
                    ("numeric", StandardScaler(), numeric_features)
                )
            else:
                transformers.append(
                    ("numeric", "passthrough", numeric_features)
                )
            preprocess = ColumnTransformer(transformers)
            estimator = Ridge(alpha=alpha, solver="lsqr") if name == "Ridge" else LinearRegression()
            model = Pipeline(
                [("preprocess", preprocess), ("regressor", estimator)]
            )
            model.fit(train[features], train["actual"])
            predicted = model.predict(test[features])
            feature_names = model.named_steps["preprocess"].get_feature_names_out()
            coefficients = model.named_steps["regressor"].coef_
            coefficient_rows.extend(
                (name, str(feature), float(coefficient))
                for feature, coefficient in zip(feature_names, coefficients)
            )
            coefficient_rows.append(
                (name, "intercept", float(model.named_steps["regressor"].intercept_))
            )
        predicted = np.maximum(predicted, 0)
        actual = test["actual"].to_numpy(dtype=float)
        mse = float(mean_squared_error(actual, predicted))
        metrics = [
            ("MAE", float(mean_absolute_error(actual, predicted))),
            ("MSE", mse),
            ("RMSE", float(np.sqrt(mse))),
            ("R2", float(r2_score(actual, predicted))),
        ]
        for metric, value in metrics:
            metric_rows.append(
                (
                    name,
                    metric,
                    value,
                    len(train),
                    len(test),
                    cutoff,
                    alpha,
                )
            )
        prediction_rows.extend(
            (
                name,
                event_date.date(),
                str(area),
                float(observed),
                float(estimate),
                float(observed - estimate),
            )
            for event_date, area, observed, estimate in zip(
                test["event_date"],
                test["district"],
                actual,
                predicted,
            )
        )
    reset_table(
        client,
        "regression_metrics",
        ["model", "metric", "value", "train_rows", "test_rows", "cutoff_date", "alpha"],
        metric_rows,
    )
    reset_table(
        client,
        "regression_predictions",
        ["model", "event_date", "district", "actual", "predicted", "residual"],
        prediction_rows,
    )
    reset_table(
        client,
        "regression_coefficients",
        ["model", "feature", "coefficient"],
        coefficient_rows,
    )
    return {
        "train_rows": len(train),
        "test_rows": len(test),
        "cutoff": cutoff,
    }


def tree_features(frame):
    result = frame.copy()
    result["hour"] = result["hour"].astype(int)
    result["weekday"] = result["weekday"].astype(int)
    result["is_weekend"] = result["is_weekend"].astype(int)
    result["domestic"] = result["domestic"].astype(int)
    for name in [
        "crime_type",
        "description",
        "location_description",
        "district",
    ]:
        result[name] = result[name].fillna("Unknown").astype(str)
    return result


def decision_tree_outputs(client):
    frame = client.query_df(
        f"""SELECT source_id, event_time, district, crime_type, description,
                   location_description, hour, weekday, is_weekend,
                   domestic, arrested
            FROM {TABLE}
            ORDER BY event_time"""
    )
    frame["event_date"] = pd.to_datetime(frame["event_time"]).dt.date
    frame = tree_features(frame)
    feature_columns = [
        "crime_type",
        "description",
        "location_description",
        "district",
        "hour",
        "weekday",
        "is_weekend",
        "domestic",
    ]
    categorical = [
        "crime_type",
        "description",
        "location_description",
        "district",
    ]
    dates = np.sort(frame["event_date"].unique())
    cutoff = dates[int(len(dates) * 0.8)]
    train_mask = frame["event_date"] < cutoff
    test_mask = frame["event_date"] >= cutoff
    train_x = frame.loc[train_mask, feature_columns]
    test_x = frame.loc[test_mask, feature_columns]
    train_y = frame.loc[train_mask, "arrested"].astype(int)
    test_y = frame.loc[test_mask, "arrested"].astype(int)
    if train_x.empty or test_x.empty:
        raise RuntimeError("Chronological classification split produced an empty partition")
    configs = [
        ("Baseline depth 8", 8, 2, 100),
        ("Depth 4", 4, 2, 100),
        ("Split 20", 8, 20, 100),
        ("Leaf 200", 8, 2, 200),
    ]
    metric_rows = []
    baseline = None
    baseline_pred = None
    baseline_probability = None
    for config_name, depth, min_split, min_leaf in configs:
        preprocess = ColumnTransformer(
            [
                (
                    "categorical",
                    OneHotEncoder(
                        handle_unknown="ignore",
                        min_frequency=20,
                    ),
                    categorical,
                ),
                ("numeric", "passthrough", ["hour", "weekday", "is_weekend", "domestic"]),
            ]
        )
        model = Pipeline(
            [
                ("preprocess", preprocess),
                (
                    "tree",
                    DecisionTreeClassifier(
                        max_depth=depth,
                        min_samples_split=min_split,
                        min_samples_leaf=min_leaf,
                        class_weight="balanced",
                        random_state=42,
                    ),
                ),
            ]
        )
        model.fit(train_x, train_y)
        prediction = model.predict(test_x).astype(int)
        probability = model.predict_proba(test_x)[:, 1]
        metrics = [
            ("Accuracy", float(accuracy_score(test_y, prediction))),
            ("Precision", float(precision_score(test_y, prediction, zero_division=0))),
            ("Recall", float(recall_score(test_y, prediction, zero_division=0))),
            ("F1", float(f1_score(test_y, prediction, zero_division=0))),
            ("ROC-AUC", float(roc_auc_score(test_y, probability))),
        ]
        metric_rows.extend(
            (
                config_name,
                depth,
                min_split,
                min_leaf,
                metric,
                value,
                len(train_x),
                len(test_x),
            )
            for metric, value in metrics
        )
        if config_name == "Baseline depth 8":
            baseline = model
            baseline_pred = prediction
            baseline_probability = probability

    assert baseline is not None
    confusion_rows = []
    for actual_value, predicted_value, count in zip(
        (0, 0, 1, 1),
        (0, 1, 0, 1),
        confusion_matrix(test_y, baseline_pred, labels=[0, 1]).ravel(),
    ):
        confusion_rows.append(
            (
                "Arrest" if actual_value else "No arrest",
                "Arrest" if predicted_value else "No arrest",
                int(count),
            )
        )
    report = classification_report(
        test_y,
        baseline_pred,
        labels=[0, 1],
        target_names=["No arrest", "Arrest"],
        output_dict=True,
        zero_division=0,
    )
    report_rows = [
        (
            class_name,
            float(report[class_name]["precision"]),
            float(report[class_name]["recall"]),
            float(report[class_name]["f1-score"]),
            int(report[class_name]["support"]),
        )
        for class_name in ["No arrest", "Arrest"]
    ]
    importances = baseline.named_steps["tree"].feature_importances_
    feature_names = baseline.named_steps["preprocess"].get_feature_names_out()
    importance_rows = sorted(
        (
            (str(name), float(value))
            for name, value in zip(feature_names, importances)
            if value > 0
        ),
        key=lambda row: row[1],
        reverse=True,
    )
    tree = baseline.named_steps["tree"].tree_
    feature_for_node = baseline.named_steps["preprocess"].get_feature_names_out()
    children_parent = {}
    for node_id, (left, right) in enumerate(
        zip(tree.children_left, tree.children_right)
    ):
        if left != right:
            children_parent[int(left)] = node_id
            children_parent[int(right)] = node_id
    node_rows = []
    for node_id in range(tree.node_count):
        is_leaf = tree.children_left[node_id] == tree.children_right[node_id]
        feature = "Leaf" if is_leaf else str(feature_for_node[tree.feature[node_id]])
        threshold = 0.0 if is_leaf else float(tree.threshold[node_id])
        class_index = int(np.argmax(tree.value[node_id][0]))
        node_rows.append(
            (
                node_id,
                children_parent.get(node_id, -1),
                int(tree.compute_node_depths()[node_id]),
                feature,
                threshold,
                int(tree.children_left[node_id]),
                int(tree.children_right[node_id]),
                int(tree.n_node_samples[node_id]),
                float(tree.impurity[node_id]),
                "Arrest" if class_index == 1 else "No arrest",
            )
        )

    # One example path for each target class, plus a correct positive prediction if available.
    example_positions = []
    for target_class in [0, 1]:
        candidates = np.flatnonzero(test_y.to_numpy() == target_class)
        if len(candidates):
            example_positions.append(int(candidates[len(candidates) // 2]))
    correct_positive = np.flatnonzero(
        (test_y.to_numpy() == 1) & (baseline_pred == 1)
    )
    if len(correct_positive):
        example_positions.append(int(correct_positive[len(correct_positive) // 2]))
    path_rows = []
    transformed_test = baseline.named_steps["preprocess"].transform(test_x)
    for path_id, position in enumerate(example_positions[:3], start=1):
        path_nodes = baseline.named_steps["tree"].decision_path(
            transformed_test[position : position + 1]
        ).indices
        clauses = []
        for node_id in path_nodes:
            if tree.children_left[node_id] == tree.children_right[node_id]:
                continue
            feature_index = int(tree.feature[node_id])
            feature_name = str(feature_for_node[feature_index])
            value = float(transformed_test[position, feature_index])
            operator = "<=" if value <= tree.threshold[node_id] else ">"
            clauses.append(
                f"{feature_name} {operator} {tree.threshold[node_id]:.3g}"
            )
        explanation = " AND ".join(clauses) or "Root-only decision"
        path_rows.append(
            (
                path_id,
                "Arrest" if int(test_y.iloc[position]) else "No arrest",
                "Arrest" if int(baseline_pred[position]) else "No arrest",
                float(baseline_probability[position]),
                explanation,
            )
        )

    baseline_dates = frame.loc[test_mask, "event_date"].to_numpy()
    prediction_rows = [
        (
            int(source_id),
            event_date,
            str(district),
            str(crime_type),
            int(actual),
            int(predicted),
            float(probability),
        )
        for source_id, event_date, district, crime_type, actual, predicted, probability in zip(
            frame.loc[test_mask, "source_id"],
            baseline_dates,
            frame.loc[test_mask, "district"],
            frame.loc[test_mask, "crime_type"],
            test_y.to_numpy(),
            baseline_pred,
            baseline_probability,
        )
    ]
    reset_table(
        client,
        "decision_tree_metrics",
        [
            "configuration",
            "max_depth",
            "min_samples_split",
            "min_samples_leaf",
            "metric",
            "value",
            "train_rows",
            "test_rows",
        ],
        metric_rows,
    )
    reset_table(
        client,
        "decision_tree_predictions",
        [
            "source_id",
            "event_date",
            "district",
            "crime_type",
            "actual",
            "predicted",
            "arrest_probability",
        ],
        prediction_rows,
    )
    reset_table(
        client,
        "decision_tree_confusion",
        ["actual_label", "predicted_label", "record_count"],
        confusion_rows,
    )
    reset_table(
        client,
        "decision_tree_report",
        ["class_label", "precision", "recall", "f1_score", "support"],
        report_rows,
    )
    reset_table(
        client,
        "decision_tree_feature_importance",
        ["feature", "importance"],
        importance_rows,
    )
    reset_table(
        client,
        "decision_tree_nodes",
        [
            "node_id",
            "parent_node",
            "depth",
            "split_feature",
            "threshold",
            "left_child",
            "right_child",
            "samples",
            "gini",
            "predicted_class",
        ],
        node_rows,
    )
    reset_table(
        client,
        "decision_tree_paths",
        [
            "path_id",
            "actual_label",
            "predicted_label",
            "arrest_probability",
            "explanation",
        ],
        path_rows,
    )
    return {
        "train_rows": len(train_x),
        "test_rows": len(test_x),
        "nodes": len(node_rows),
        "paths": len(path_rows),
    }


def findings_outputs(client, preprocessing):
    queries = [
        (
            "Leading crime type",
            f"SELECT crime_type, count() AS n FROM {TABLE} GROUP BY crime_type ORDER BY n DESC LIMIT 1",
            lambda row: (str(row[0]), f"{int(row[1]):,} incidents"),
        ),
        (
            "Highest-volume district",
            f"SELECT district, count() AS n FROM {TABLE} GROUP BY district ORDER BY n DESC LIMIT 1",
            lambda row: (str(row[0]), f"{int(row[1]):,} incidents"),
        ),
        (
            "Peak incident hour",
            f"SELECT hour, count() AS n FROM {TABLE} GROUP BY hour ORDER BY n DESC LIMIT 1",
            lambda row: (f"{int(row[0]):02d}:00", f"{int(row[1]):,} incidents"),
        ),
        (
            "Leading reported location",
            f"SELECT location_description, count() AS n FROM {TABLE} GROUP BY location_description ORDER BY n DESC LIMIT 1",
            lambda row: (str(row[0]), f"{int(row[1]):,} incidents"),
        ),
        (
            "Recorded arrest outcomes",
            f"SELECT sum(arrested), round(100.0 * sum(arrested) / count(), 1) FROM {TABLE}",
            lambda row: (f"{int(row[0]):,}", f"{float(row[1]):.1f}% of incidents"),
        ),
        (
            "Domestic incidents",
            f"SELECT sum(domestic), round(100.0 * sum(domestic) / count(), 1) FROM {TABLE}",
            lambda row: (f"{int(row[0]):,}", f"{float(row[1]):.1f}% of incidents"),
        ),
        (
            "Night-time incidents",
            f"SELECT sum(is_night), round(100.0 * sum(is_night) / count(), 1) FROM {TABLE}",
            lambda row: (f"{int(row[0]):,}", f"{float(row[1]):.1f}% of incidents"),
        ),
        (
            "Peak month",
            f"SELECT formatDateTime(toStartOfMonth(event_time), '%Y-%m'), count() AS n FROM {TABLE} GROUP BY 1 ORDER BY n DESC LIMIT 1",
            lambda row: (str(row[0]), f"{int(row[1]):,} incidents"),
        ),
        (
            "Records missing coordinates",
            f"SELECT countIf(isNull(latitude) OR isNull(longitude)) FROM {TABLE}",
            lambda row: (f"{int(row[0]):,}", "records with a missing coordinate"),
        ),
    ]
    findings = []
    details = [
        "Counts are descriptive, not population-adjusted risk rates.",
        "District totals are incident volume, not risk rates.",
        "The hour is the recorded incident time.",
        "Location descriptions are source labels; blanks are grouped as Unknown.",
        "Recorded arrest is an outcome flag, not a severity measure.",
        "The domestic indicator is recorded in the source.",
        "Night is defined as 22:00–04:59.",
        "Month totals can reflect reporting and calendar effects.",
        "Missing coordinates are retained and are not imputed.",
    ]
    for order, (name, query, formatter) in enumerate(queries, start=1):
        value, measure = formatter(client.query(query).result_rows[0])
        findings.append((order, name, value, f"{measure}. {details[order - 1]}"))
    findings.append(
        (
            10,
            "Repeated case-number rows",
            f"{preprocessing['case_number_duplicate_rows']:,}",
            "Rows with repeated case numbers were reported separately and retained; repeats were not assumed to be duplicate incidents.",
        )
    )
    reset_table(
        client,
        "analytical_findings",
        ["finding_order", "finding", "value", "detail"],
        findings,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw", default=str(ROOT / "data" / "raw" / "source.csv"))
    parser.add_argument(
        "--curated", default=str(ROOT / "data" / "processed" / "curated.csv")
    )
    parser.add_argument(
        "--skip-load",
        action="store_true",
        help="Use the already loaded incidents table without rebuilding it from the curated CSV.",
    )
    args = parser.parse_args()
    client = create_client()
    client.command(f"CREATE DATABASE IF NOT EXISTS {DATABASE}")
    client.command(f"DROP TABLE IF EXISTS {DATABASE}.decision_tree_predictions")
    ddl = ROOT / "sql" / "grafana_analytics.sql"
    for statement in ddl.read_text(encoding="utf-8").split(";"):
        statement = statement.strip()
        if statement and not statement.upper().startswith("CREATE OR REPLACE VIEW"):
            client.command(statement)
    if not args.skip_load:
        rows = rebuild_incidents(client, args.curated)
        print(f"Loaded and reconciled {rows:,} incidents.")
    for statement in ddl.read_text(encoding="utf-8").split(";"):
        statement = statement.strip()
        if statement.upper().startswith("CREATE OR REPLACE VIEW"):
            client.command(statement)
    started = time.perf_counter()
    preprocessing = preprocessing_outputs(client, args.raw, args.curated)
    print("Preprocessing outputs:", preprocessing)
    associations = association_outputs(client)
    print("Association mining outputs:", associations)
    regression = regression_outputs(client)
    print("Regression outputs:", regression)
    decision_tree = decision_tree_outputs(client)
    print("Decision-tree outputs:", decision_tree)
    findings_outputs(client, preprocessing)
    elapsed = time.perf_counter() - started
    print(f"Analytics outputs completed in {elapsed:.1f} seconds.")
    client.close()


if __name__ == "__main__":
    main()
