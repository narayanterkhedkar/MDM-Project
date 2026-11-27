-- Roll-up, drill-down, slice, dice, pivot and cube examples
SELECT year,SUM(incident_count) FROM fact_crime_incident JOIN dim_date USING(date_key) GROUP BY year;
SELECT year,month,SUM(incident_count) FROM fact_crime_incident JOIN dim_date USING(date_key) GROUP BY year,month ORDER BY year,month;
SELECT primary_type,SUM(incident_count) FROM fact_crime_incident JOIN dim_crime_type USING(crime_type_key) JOIN dim_date USING(date_key) WHERE year=2025 GROUP BY primary_type ORDER BY 2 DESC;
SELECT district,primary_type,SUM(night_incident_count) FROM fact_crime_incident JOIN dim_location USING(location_key) JOIN dim_crime_type USING(crime_type_key) GROUP BY 1,2;
SELECT month,district,primary_type,SUM(incident_count) FROM fact_crime_incident JOIN dim_date USING(date_key) JOIN dim_location USING(location_key) JOIN dim_crime_type USING(crime_type_key) GROUP BY CUBE(month,district,primary_type);
