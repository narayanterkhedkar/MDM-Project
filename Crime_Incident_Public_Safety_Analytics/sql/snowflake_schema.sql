CREATE TABLE dim_geography(geography_key BIGSERIAL PRIMARY KEY,district TEXT,beat TEXT,ward TEXT,community_area TEXT,latitude_band NUMERIC,longitude_band NUMERIC);
CREATE TABLE dim_location_type(location_type_key BIGSERIAL PRIMARY KEY,location_description TEXT,location_group TEXT);
CREATE TABLE dim_crime_class(crime_class_key BIGSERIAL PRIMARY KEY,primary_type TEXT,description TEXT,iucr TEXT,fbi_code TEXT);
CREATE TABLE dim_date(date_key INT PRIMARY KEY,full_date DATE,day INT,day_name TEXT,week INT,month INT,quarter INT,year INT,is_weekend BOOLEAN);
CREATE TABLE dim_time(time_key INT PRIMARY KEY,hour INT,minute INT,time_band TEXT);
CREATE TABLE fact_crime_snowflake(incident_key BIGSERIAL PRIMARY KEY,date_key INT REFERENCES dim_date,time_key INT REFERENCES dim_time,crime_class_key BIGINT REFERENCES dim_crime_class,geography_key BIGINT REFERENCES dim_geography,location_type_key BIGINT REFERENCES dim_location_type,arrest_flag BOOLEAN,domestic_flag BOOLEAN,night_flag BOOLEAN,incident_count INT DEFAULT 1);
