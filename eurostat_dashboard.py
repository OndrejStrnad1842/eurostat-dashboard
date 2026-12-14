"""Eurostat EU-27 macro dashboard. Run: pip install streamlit requests pandas plotly; streamlit run eurostat_dashboard.py"""
import datetime as dt
import itertools
import requests
import pandas as pd
import streamlit as st
import plotly.express as px

st.set_page_config(page_title="Eurostat | Makroekonomický přehled EU", layout="wide")
st.title("Makroekonomický přehled EU-27")
st.caption("Zdroj: Eurostat Statistics API · data se načítají při otevření a po obnovení mezipaměti")
EU = {"AT":"Rakousko","BE":"Belgie","BG":"Bulharsko","HR":"Chorvatsko","CY":"Kypr","CZ":"Česko","DK":"Dánsko","EE":"Estonsko","FI":"Finsko","FR":"Francie","DE":"Německo","EL":"Řecko","HU":"Maďarsko","IE":"Irsko","IT":"Itálie","LV":"Lotyšsko","LT":"Litva","LU":"Lucembursko","MT":"Malta","NL":"Nizozemsko","PL":"Polsko","PT":"Portugalsko","RO":"Rumunsko","SK":"Slovensko","SI":"Slovinsko","ES":"Španělsko","SE":"Švédsko"}
# Každá definice je konkrétní řez datovou kostkou Eurostatu.
IND = {
 "Reálný růst HDP (% meziročně)": ("nama_10_gdp", {"freq":"A","unit":"CLV_PCH_PRE","na_item":"B1G"}, "%"),
 "Nominální HDP (mil. EUR)": ("nama_10_gdp", {"freq":"A","unit":"CP_MEUR","na_item":"B1G"}, "mil. EUR"),
 "Saldo vládního sektoru (% HDP)": ("gov_10dd_edpt1", {"freq":"A","unit":"PC_GDP","sector":"S13","na_item":"B9"}, "% HDP"),
 "Dluh vládního sektoru (% HDP)": ("gov_10dd_edpt1", {"freq":"A","unit":"PC_GDP","sector":"S13","na_item":"GD"}, "% HDP"),
 "Míra nezaměstnanosti (% pracovní síly)": ("une_rt_a", {"freq":"A","unit":"PC_ACT","sex":"T","age":"Y15-74"}, "%"),
 "Inflace HICP (roční průměrná změna, %)": ("prc_hicp_aind", {"freq":"A","unit":"RCH_A","coicop":"CP00"}, "%"),
}
API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"

def unpack_jsonstat(j):
    dims = j["id"]
    size = j["size"]
    categories = []
    for d in dims:
        ix = j["dimension"][d]["category"]["index"]
        categories.append([k for k, v in sorted(ix.items(), key=lambda kv: kv[1])])
    vals = j.get("value", {})
    status = j.get("status", {})
    rows = []
    for position, labels in enumerate(itertools.product(*categories)):
        v = vals.get(str(position)) if isinstance(vals, dict) else (vals[position] if position < len(vals) else None)
        if v is None: continue
        row = dict(zip(dims, labels))
        row.update(value=v, flag=(status.get(str(position), "") if isinstance(status, dict) else ""))
        rows.append(row)
    return pd.DataFrame(rows)

@st.cache_data(ttl=21600, show_spinner=False)
def load_indicator(name, first_year):
    dataset, filters, unit = IND[name]
    params = {**filters, "sinceTimePeriod":str(first_year), "lang":"EN", "format":"JSON"}
    # geo opakovaně, aby odpověď obsahovala pouze 27 států EU
    pairs = list(params.items()) + [("geo", c) for c in EU]
    r = requests.get(API + dataset, params=pairs, timeout=75, headers={"User-Agent":"EU27MacroDashboard/1.0"})
    r.raise_for_status()
    df = unpack_jsonstat(r.json())
    if df.empty: raise ValueError("Eurostat pro zvolený ukazatel nevrátil žádné hodnoty.")
    timecol = "time" if "time" in df.columns else "TIME_PERIOD"
    df = df.rename(columns={timecol:"Rok", "geo":"Kód", "value":"Hodnota", "flag":"Příznak"})
    df = df[df["Kód"].isin(EU)].copy()
    df["Rok"] = pd.to_numeric(df["Rok"], errors="coerce")
    df = df.dropna(subset=["Rok"])
    df["Rok"] = df["Rok"].astype(int)
    df["Stát"] = df["Kód"].map(EU)
    df["Ukazatel"] = name
    df["Dataset"] = dataset
    df["Jednotka"] = unit
    return df[["Stát","Kód","Rok","Ukazatel","Hodnota","Jednotka","Příznak","Dataset"]]

with st.sidebar:
    st.header("Nastavení")
    indicator = st.selectbox("Ukazatel", list(IND))
    first = st.number_input("Od roku", min_value=1995, max_value=dt.date.today().year, value=2015)
    selected = st.multiselect("Státy pro časový graf", list(EU), default=["CZ","DE","PL","SK"], format_func=lambda c: EU[c])
    if st.button("Načíst znovu (vymazat cache)"):
        load_indicator.clear()
        st.rerun()
try:
    with st.spinner("Načítám aktuální data Eurostatu..."):
        data = load_indicator(indicator, int(first))
except Exception as e:
    st.error(f"Načtení selhalo: {e}")
    st.info("Zkontrolujte internetové připojení a parametry datasetu. Eurostat může dočasně změnit strukturu dat nebo být nedostupný.")
    st.stop()
years = sorted(data["Rok"].unique(), reverse=True)
year = st.selectbox("Referenční rok", years)
current = data[data["Rok"] == year].sort_values("Hodnota", ascending=False)
st.metric("Počet států s dostupným údajem", f"{len(current)} / 27")
st.caption("Chybějící země nejsou nahrazovány odhadem. Pořadí je sestupně podle hodnoty, nikoli podle ekonomického hodnocení.")
left, right = st.columns([1.2, 1])
with left:
    fig = px.bar(current, x="Stát", y="Hodnota", title=f"{indicator} · {year}", hover_data=["Kód","Příznak"])
    fig.update_layout(xaxis_tickangle=-55)
    st.plotly_chart(fig, use_container_width=True)
with right:
    st.dataframe(current[["Stát","Hodnota","Jednotka","Příznak"]].reset_index(drop=True), use_container_width=True, hide_index=True)
if selected:
    sub = data[data["Kód"].isin(selected)].sort_values("Rok")
    st.plotly_chart(px.line(sub, x="Rok", y="Hodnota", color="Stát", markers=True, title="Vývoj v čase"), use_container_width=True)
st.download_button("Stáhnout všechna dostupná data (CSV)", data.to_csv(index=False).encode("utf-8-sig"), file_name=f"eurostat_{IND[indicator][0]}_{dt.date.today().isoformat()}.csv", mime="text/csv")
st.markdown(f"**Zdroj:** [Eurostat, {IND[indicator][0]}](https://ec.europa.eu/eurostat/databrowser/view/{IND[indicator][0]}/default/table) · [Metodika API](https://ec.europa.eu/eurostat/en/web/user-guides/data-browser/api-data-access/api-getting-started/api) · datum načtení: {dt.date.today().isoformat()} (lokální datum serveru).")
st.info("Metodika: roční údaje; HDP dle ESA 2010, saldo a dluh sektoru S.13; HICP harmonizovaný index spotřebitelských cen; nezaměstnanost dle výběrového šetření pracovních sil. Příznaky (např. p = předběžné, e = odhad) jsou zachovány. Eurostat reviduje historické řady. Pro oficiální publikaci ověřte aktuální metadata a případné zlomy v řadách.")
