from pyspark.sql import SparkSession
from pyspark.sql.functions import from_json,col,window,count,sum as sum_,to_timestamp
from pyspark.sql.types import *
schema=StructType([StructField('event_id',StringType()),StructField('event_time',StringType()),StructField('primary_type',StringType()),StructField('district',StringType()),StructField('community_area',StringType()),StructField('arrest',BooleanType()),StructField('domestic',BooleanType()),StructField('night',BooleanType())])
spark=SparkSession.builder.appName('crime-sim-stream').getOrCreate()
raw=spark.readStream.format('kafka').option('kafka.bootstrap.servers','kafka:9092').option('subscribe','crime-events').option('startingOffsets','latest').load()
e=raw.select(from_json(col('value').cast('string'),schema).alias('e')).select('e.*').withColumn('event_time',to_timestamp('event_time'))
a=e.withWatermark('event_time','2 minutes').groupBy(window('event_time','1 minute'),col('district')).agg(count('*').alias('incidents'),sum_(col('arrest').cast('int')).alias('arrests'),sum_(col('domestic').cast('int')).alias('domestic_count'),sum_(col('night').cast('int')).alias('night_count'))
a.writeStream.outputMode('append').format('console').start().awaitTermination()
