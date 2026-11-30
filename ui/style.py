"""Workspace styles. Only application-owned CSS is inserted into the page."""

WORKSPACE_CSS = """
<style>
:root { font-variant-numeric: tabular-nums; }
[data-testid="stAppViewContainer"] {
    background: radial-gradient(ellipse at 95% 0%, #152b39 0%, transparent 35%), #0b141f;
}
[data-testid="stHeader"] { background: transparent; }
[data-testid="stSidebar"] {background: #101d2a; border-right: 1px solid #2a3b48;}
[data-testid="stSidebar"] h2 {letter-spacing:-0.045em;}
[data-testid="stSidebar"] [role="radiogroup"] { gap: .13rem; }
[data-testid="stSidebar"] [role="radiogroup"] label {
    padding: .24rem .45rem; border-radius: .4rem; margin:0;
}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
    background: #203c43; color: #a9efe0;
}
[data-testid="stMetric"] {
    background: #132230; border: 1px solid #2a3d4d; padding: 1rem;
    border-radius: .65rem; height: 100%;
}
[data-testid="stMetricLabel"] { color: #b3c4d0; }
[data-testid="stMetricValue"] { font-size: clamp(1.25rem, 2.1vw, 2rem); }
[data-testid="stMetricValue"] > div {white-space:normal;overflow-wrap:anywhere}
[data-testid="stExpander"], [data-testid="stFileUploaderDropzone"] { border-radius: .65rem; }
[data-testid="stText"] {white-space:pre-wrap;overflow-wrap:anywhere;}
[data-testid="stMainBlockContainer"] { max-width: 1440px; padding-top: 3.2rem; }
h1,h2,h3 {letter-spacing:-.035em;line-height:1.16;}
[data-testid="stMain"] h1 { font-size: clamp(2rem,3vw,2.85rem); }
@media (max-width: 640px) {
    [data-testid="stMainBlockContainer"] {padding:3.4rem 1rem 2rem;}
}
</style>
"""
