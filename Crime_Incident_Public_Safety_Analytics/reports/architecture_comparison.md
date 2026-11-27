# Architecture comparison and recommendation
|Aspect|Batch|Distributed|Real-time simulation|
|---|---|---|---|
|Arrival|Periodic|Bulk/partitioned|Continuous replay|
|Processing|Python ETL|Spark|Kafka + Spark Structured Streaming|
|Storage|PostgreSQL|Citus/PostgreSQL|ClickHouse|
|Latency|Batch|Batch/parallel|Near-real-time during replay|
|Historical analysis|Excellent|Excellent|Moderate/operational|
|Live monitoring|Weak|Limited|Excellent|
|Scale|Moderate|Horizontal|Horizontal|
|Complexity|Low|Medium|High|

Hybrid recommendation: PostgreSQL for governed historical reporting, Spark/Citus for large measured workloads, and Kafka/Spark/ClickHouse for operational replay dashboards. Benchmarks depend on hardware and must be run; this package does not fabricate timings. Avoid predictive-policing claims.
