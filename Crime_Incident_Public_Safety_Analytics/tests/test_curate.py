import pandas as pd
from src.curate import curate
def test_date_and_flags():
 x=pd.DataFrame({'Date':['2024-01-01 01:00'],'Case Number':['A'],'Primary Type':['THEFT'],'Arrest':[False],'Domestic':[False],'Description':['x'],'Location Description':['STREET'],'IUCR':['1'],'FBI Code':['A'],'Community Area':[1],'Latitude':[41.0],'Longitude':[-87.0]})
 c,a=curate(x);assert c.Hour.iloc[0]==1 and c.IsNightIncident.iloc[0] and len(c)==1
