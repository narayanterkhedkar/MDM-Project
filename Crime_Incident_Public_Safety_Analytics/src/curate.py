import pandas as pd, numpy as np, argparse, json
def profile(df):
 return pd.DataFrame({'column':df.columns,'dtype':df.dtypes.astype(str),'missing':df.isna().sum().values,'missing_pct':df.isna().mean().values,'unique':df.nunique().values})
def curate(df):
 df=df.copy(); df['Date']=pd.to_datetime(df.Date,errors='coerce'); df=df[df.Date.dt.year.isin([2024,2025])]
 exact=int(df.duplicated().sum()); cases=int(df.duplicated(subset=['Case Number']).sum()); df=df.drop_duplicates()
 for c in ['Primary Type','Description','Location Description','IUCR','FBI Code']: df[c]=df[c].astype('string').str.strip().replace({'':pd.NA})
 df['Hour']=df.Date.dt.hour; df['Minute']=df.Date.dt.minute; df['DayOfWeek']=df.Date.dt.dayofweek; df['DayName']=df.Date.dt.day_name(); df['Month']=df.Date.dt.month; df['Quarter']=df.Date.dt.quarter; df['Week']=df.Date.dt.isocalendar().week.astype(int); df['IsWeekend']=df.DayOfWeek>=5
 df['TimeBand']=df.Hour.map(lambda h:'Morning' if 5<=h<12 else 'Afternoon' if 12<=h<17 else 'Evening' if 17<=h<21 else 'Night'); df['IsNightIncident']=df.Hour.isin([22,23,0,1,2,3,4]); df['ArrestFlag']=df.Arrest.fillna(False).astype(bool); df['DomesticFlag']=df.Domestic.fillna(False).astype(bool)
 df['CrimeCategoryGroup']=df['Primary Type'].fillna('Unknown').map(lambda x:'Violent' if x in {'HOMICIDE','BATTERY','ASSAULT','ROBBERY','CRIMINAL SEXUAL ASSAULT','SEX OFFENSE'} else 'Property' if x in {'BURGLARY','THEFT','MOTOR VEHICLE THEFT','CRIMINAL DAMAGE','ARSON'} else 'Other')
 loc=df['Location Description'].fillna('UNKNOWN').str.upper()
 df['LocationGroup']=np.where(loc.str.contains('STREET|SIDEWALK|ALLEY|PARKING LOT|GAS STATION'),'Outdoor/Public',np.where(loc.str.contains('RESIDENCE|APARTMENT|HOUSE'),'Residential',np.where(loc.str.contains('SCHOOL|COLLEGE|UNIVERSITY'),'Education',np.where(loc.str.contains('STORE|RETAIL|COMMERCIAL'),'Commercial','Other/Unknown'))))
 df['CommunityAreaBand']=pd.to_numeric(df['Community Area'],errors='coerce').map(lambda v:'Unknown' if pd.isna(v) else '1-25' if v<=25 else '26-50' if v<=50 else '51-77')
 df['LatitudeBand']=pd.to_numeric(df.Latitude,errors='coerce').round(2); df['LongitudeBand']=pd.to_numeric(df.Longitude,errors='coerce')
 df['IncidentDensityBand']='Not calculated (population denominator unavailable)'
 return df,{'exact_duplicates':exact,'repeated_case_numbers':cases,'curated_rows':len(df)}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--input',default='data/raw/source.csv');p.add_argument('--output',default='data/processed/curated.csv');a=p.parse_args()
 raw=pd.read_csv(a.input,low_memory=False); profile(raw).to_csv('data/results/profile.csv',index=False);clean,audit=curate(raw);clean.to_csv(a.output,index=False);open('data/results/curation_audit.json','w').write(json.dumps(audit,indent=2));print(audit)
