-- FactAreaDailyPublicSafety grain: community area/district by date
CREATE TABLE fact_area_daily_public_safety(date_key INT REFERENCES dim_date,district TEXT,community_area TEXT,incident_count BIGINT,arrest_count BIGINT,domestic_count BIGINT,night_count BIGINT,distinct_crime_types INT,PRIMARY KEY(date_key,district,community_area));
-- Load from incident fact and shared dimensions after ETL.
INSERT INTO fact_area_daily_public_safety
SELECT f.date_key,l.district,l.community_area,SUM(f.incident_count),SUM(f.arrest_count),SUM(f.domestic_incident_count),SUM(f.night_incident_count),COUNT(DISTINCT c.primary_type)
FROM fact_crime_incident f JOIN dim_location l USING(location_key) JOIN dim_crime_type c USING(crime_type_key)
GROUP BY f.date_key,l.district,l.community_area;
