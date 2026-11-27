from pyspark.sql import SparkSession
spark=SparkSession.builder.appName('crime-dw-parallel').getOrCreate()
df=spark.read.option('header',True).option('inferSchema',True).csv('data/processed/curated.csv')
print('partition count',df.rdd.getNumPartitions());df.groupBy('District').count().orderBy('count',ascending=False).show()
print('partition skew counts',df.rdd.mapPartitions(lambda rows:[sum(1 for _ in rows)]).collect())
