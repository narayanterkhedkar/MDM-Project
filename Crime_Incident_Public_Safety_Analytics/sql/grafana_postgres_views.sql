CREATE SCHEMA IF NOT EXISTS dw;
CREATE SCHEMA IF NOT EXISTS staging;

ALTER TABLE public.fact_crime_incident
    ADD COLUMN IF NOT EXISTS batch_id TEXT NOT NULL DEFAULT 'INITIAL_LOAD';
ALTER TABLE public.fact_crime_incident
    ADD COLUMN IF NOT EXISTS load_timestamp TIMESTAMPTZ NOT NULL DEFAULT now();

CREATE OR REPLACE VIEW staging.stg_crimes AS
SELECT * FROM public.staging_crime;

CREATE OR REPLACE VIEW dw.dimdate AS
SELECT date_key AS datekey, full_date AS fulldate, day, day_name AS dayname,
       week, month, quarter, year, is_weekend AS isweekend
FROM public.dim_date;

CREATE OR REPLACE VIEW dw.dimtime AS
SELECT time_key AS timekey, hour, minute, time_band AS timeband
FROM public.dim_time;

CREATE OR REPLACE VIEW dw.dimcrimetype AS
SELECT crime_type_key AS crimetypekey, iucr, primary_type AS primarytype,
       description, fbi_code AS fbicode
FROM public.dim_crime_type;

CREATE OR REPLACE VIEW dw.dimlocation AS
SELECT location_key AS locationkey, district, beat, ward,
       community_area AS communityarea,
       location_description AS locationdescription,
       latitude_band AS latitudeband, longitude_band AS longitudeband
FROM public.dim_location;

CREATE OR REPLACE VIEW dw.dimincidentcontext AS
SELECT context_key AS contextkey, domestic_flag AS domesticflag,
       arrest_flag AS arrestflag, night_flag AS nightflag
FROM public.dim_incident_context;

CREATE OR REPLACE VIEW dw.factcrimeincident AS
SELECT incident_key AS incidentkey, source_id AS sourceid,
       date_key AS datekey, time_key AS timekey,
       crime_type_key AS crimetypekey, location_key AS locationkey,
       context_key AS contextkey, incident_count AS incidentcount,
       arrest_count AS arrestcount,
       domestic_incident_count AS domesticincidentcount,
       night_incident_count AS nightincidentcount,
       batch_id, load_timestamp
FROM public.fact_crime_incident;

CREATE OR REPLACE VIEW dw.factareadailypublicsafety AS
SELECT f.date_key AS datekey, l.district,
       l.community_area AS communityarea,
       sum(f.incident_count)::BIGINT AS incidentcount,
       sum(f.arrest_count)::BIGINT AS arrestcount,
       sum(f.domestic_incident_count)::BIGINT AS domesticcount,
       sum(f.night_incident_count)::BIGINT AS nightcount,
       count(DISTINCT c.primary_type)::INTEGER AS distinctcrimetypes
FROM public.fact_crime_incident f
JOIN public.dim_location l ON l.location_key = f.location_key
JOIN public.dim_crime_type c ON c.crime_type_key = f.crime_type_key
GROUP BY f.date_key, l.district, l.community_area;
