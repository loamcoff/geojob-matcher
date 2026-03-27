"""
GeoJob Matcher — Streamlit UI
Run: streamlit run frontend/app.py
"""
import streamlit as st
import httpx

API_BASE = "http://localhost:8000/api/v1"

st.set_page_config(page_title="GeoJob Matcher", page_icon="🔍", layout="centered")
st.title("🔍 GeoJob Matcher")
st.caption("Hitta jobb i ditt område och matcha dem mot ditt CV med AI.")

# ---------------------------------------------------------------------------
# Input form
# ---------------------------------------------------------------------------
with st.form("search_form"):
    col1, col2 = st.columns([1, 1])
    with col1:
        postal_code = st.text_input("Postnummer", placeholder="11157")
    with col2:
        max_companies = st.slider("Max antal företag", 1, 20, 5)

    cv_text = st.text_area(
        "Klistra in ditt CV",
        height=250,
        placeholder="Klistra in ditt CV som ren text här...",
    )
    submitted = st.form_submit_button("🚀 Sök jobb", use_container_width=True)

# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------
if submitted:
    if not postal_code:
        st.error("Fyll i ett postnummer.")
    elif not cv_text.strip():
        st.error("Klistra in ditt CV.")
    else:
        with st.spinner("Söker och analyserar jobbannonser..."):
            try:
                resp = httpx.post(
                    f"{API_BASE}/search",
                    json={
                        "postal_code": postal_code,
                        "cv_text": cv_text,
                        "max_companies": max_companies,
                    },
                    timeout=120.0,
                )
                resp.raise_for_status()
                data = resp.json()
            except httpx.HTTPStatusError as exc:
                st.error(f"API-fel: {exc.response.text}")
                st.stop()
            except Exception as exc:
                st.error(f"Kunde inte nå API:et: {exc}")
                st.stop()

        # ---------------------------------------------------------------------------
        # Results
        # ---------------------------------------------------------------------------
        st.success(
            f"Hittade **{data['job_pages_found']} jobbannonssidor** hos "
            f"**{data['companies_searched']} företag** nära {data['postal_code']}."
        )

        matches = data.get("matches", [])
        if not matches:
            st.info("Inga matchningar hittades. Prova ett annat postnummer eller uppdatera ditt CV.")
        else:
            st.subheader(f"Top {len(matches)} matchningar")
            for m in matches:
                score_pct = int(m["score"] * 100)
                color = "🟢" if m["score"] >= 0.7 else "🟡" if m["score"] >= 0.4 else "🔴"

                with st.expander(
                    f"{color} **{m['company_name']}** — {m.get('job_title') or 'Okänd tjänst'} ({score_pct}%)"
                ):
                    st.markdown(f"**Källa:** [{m['job_url']}]({m['job_url']})")
                    st.markdown(f"**Matchningsgrad:** {score_pct}%")
                    st.markdown(f"**Motivering:** {m['reasoning']}")
                    if m.get("snippet"):
                        st.caption(f"_{m['snippet']}_")

# ---------------------------------------------------------------------------
# Debug: raw scrape
# ---------------------------------------------------------------------------
with st.expander("🔧 Felsökning — visa råskrapade sidor"):
    debug_postal = st.text_input("Postnummer (debug)", key="debug_postal")
    if st.button("Skrapa utan AI-matchning"):
        if debug_postal:
            with st.spinner("Skrapar..."):
                try:
                    r = httpx.post(
                        f"{API_BASE}/scrape",
                        params={"postal_code": debug_postal, "max_companies": 3},
                        timeout=60.0,
                    )
                    r.raise_for_status()
                    st.json(r.json())
                except Exception as exc:
                    st.error(str(exc))
