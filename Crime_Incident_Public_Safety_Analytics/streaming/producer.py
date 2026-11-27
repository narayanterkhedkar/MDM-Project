# Historical source replay is simulated real-time, not a live feed.
import pandas as pd,json,time,os
from kafka import KafkaProducer
producer=KafkaProducer(bootstrap_servers=os.getenv('KAFKA_BOOTSTRAP','localhost:9092'),value_serializer=lambda x:json.dumps(x,default=str).encode())
df=pd.read_csv('data/processed/curated.csv',low_memory=False);df['Date']=pd.to_datetime(df.Date);df=df.sort_values('Date')
rate=float(os.getenv('REPLAY_RECORDS_PER_SECOND','40'))
for row in df.to_dict('records'):
 event={'event_id':row['ID'],'event_time':row['Date'],'primary_type':row['Primary Type'],'district':row['District'],'community_area':row['Community Area'],'arrest':bool(row['ArrestFlag']),'domestic':bool(row['DomesticFlag']),'night':bool(row['IsNightIncident'])}
 producer.send('crime-events',key=None,value=event);time.sleep(1/rate)
