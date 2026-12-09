"""Build the WEO release-date table for the IMF historical forecasts file.
Rule: available_month = later of (title month, IMF-listed publication month);
available_date = last calendar day of that month. Unverified 1990-1997 dates
get one extra month, to avoid look-ahead."""
import sys, pandas as pd
out = sys.argv[1]
# vintage: (title month, IMF-listed date or None, note)
T = {}
for y in range(1990, 1998):
    T[f"S{y}"] = (f"{y}-05", None, "unverified: title month + 1")
    T[f"F{y}"] = (f"{y}-10", None, "unverified: title month + 1")
T["S1993"] = ("1993-05", "1993-06-15", "IMF listing (publication date after title month)")
T["F1994"] = ("1994-10", "1994-10-14", "IMF listing")
T["F1995"] = ("1995-10", "1995-10-30", "IMF listing")
listed = {  # from the IMF WEO publications API, 2026-12-04
 "S1998":"1998-05-01","F1998":"1998-10-01","S1999":"1999-05-01","F1999":"1999-09-22",
 "S2000":"2000-05-12","F2000":"2000-09-19","S2001":"2001-05-01","F2001":"2001-10-31",
 "S2002":"2002-04-18","F2002":"2002-09-25","S2003":"2003-04-09","F2003":"2003-09-13",
 "S2004":"2004-04-14","F2004":"2004-09-29","S2005":"2005-04-07","F2005":"2005-09-14",
 "S2006":"2006-04-13","F2006":"2006-09-14","S2007":"2007-04-11","F2007":"2007-10-09",
 "S2008":"2008-04-03","F2008":"2008-10-02","S2009":"2009-04-16","F2009":"2009-10-01",
 "S2010":"2010-04-14","F2010":"2010-10-06","S2011":"2011-04-11","F2011":"2011-09-21",
 "S2012":"2012-04-17","F2012":"2012-10-09","S2013":"2013-04-16","F2013":"2013-10-07",
 "S2014":"2014-04-03","F2014":"2014-10-07","S2015":"2015-04-07","F2015":"2015-09-28",
 "S2016":"2016-04-12","F2016":"2016-10-04","S2017":"2017-04-18","F2017":"2017-10-10",
 "S2018":"2018-04-09","F2018":"2018-10-03","S2019":"2019-04-02","F2019":"2019-10-15",
 "S2020":"2020-04-06","F2020":"2020-10-08","S2021":"2021-03-23","F2021":"2021-10-12",
 "S2022":"2022-04-19","F2022":"2022-10-11","S2023":"2023-04-11","F2023":"2023-10-10",
 "S2024":"2024-04-16","F2024":"2024-10-22","S2025":"2025-04-22","F2025":"2025-10-14",
 "S2026":"2026-04-14","F2026":"2026-10-13"}
title = {"S1998":"1998-05","F1998":"1998-10","S1999":"1999-05","F1999":"1999-10",
 "S2000":"2000-05","F2000":"2000-10","S2001":"2001-05","F2001":"2001-10",
 "F2002":"2002-09","F2003":"2003-09","F2004":"2004-09","F2005":"2005-09","F2006":"2006-09",
 "F2011":"2011-09"}
for v, d in listed.items():
    tm = title.get(v, f"{v[1:]}-{'04' if v[0]=='S' else '10'}")  # all spring issues since 2002 are April
    T[v] = (tm, d, "IMF listing")
rows=[]
for v,(tm,ld,note) in T.items():
    m = max(pd.Period(tm,"M"), pd.Period(ld[:7],"M")) if ld else pd.Period(tm,"M")
    if note.startswith("unverified"): m += 1
    if ld and pd.Period(ld[:7],"M") < pd.Period(tm,"M"): note += "; listed date before title month (likely early chapter release): title month used"
    rows.append(dict(vintage=v, title_month=tm, imf_listed_date=ld, available_date=m.to_timestamp(how="end").date(), note=note))
df=pd.DataFrame(rows)
df["k"]=df.vintage.str[1:].astype(int)*2+(df.vintage.str[0]=="F"); df=df.sort_values("k").drop(columns="k")
assert len(df)==74 and df.vintage.is_unique
df.to_csv(out,index=False); print(df.to_string(index=False))
