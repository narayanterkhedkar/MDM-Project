-- Q1 monthly/daily/hourly counts; Q2 offense types; Q3 districts/areas; Q4 locations
SELECT date_trunc('month',date),COUNT(*) FROM staging_crime GROUP BY 1 ORDER BY 1;
SELECT primary_type,COUNT(*) FROM staging_crime GROUP BY 1 ORDER BY 2 DESC;
SELECT district,community_area,COUNT(*) FROM staging_crime GROUP BY 1,2 ORDER BY 3 DESC;
SELECT location_description,COUNT(*) FROM staging_crime GROUP BY 1 ORDER BY 2 DESC;
SELECT primary_type,arrest,COUNT(*) FROM staging_crime GROUP BY 1,2;
SELECT domestic,COUNT(*) FROM staging_crime GROUP BY 1;
SELECT EXTRACT(hour FROM date),COUNT(*) FROM staging_crime GROUP BY 1 ORDER BY 2 DESC;
SELECT district,EXTRACT(hour FROM date),COUNT(*) FROM staging_crime GROUP BY 1,2 ORDER BY 3 DESC;
SELECT primary_type,location_description,arrest,domestic,COUNT(*) FROM staging_crime GROUP BY 1,2,3,4 ORDER BY 5 DESC;
SELECT date::date,district,community_area,COUNT(*) FROM staging_crime GROUP BY 1,2,3;
