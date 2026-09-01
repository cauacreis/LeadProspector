import streamlit as st
import asyncio
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime, timedelta

from leadprospector.analytics.metrics import get_analytics


st.set_page_config(
    page_title="LeadProspector Dashboard",
    page_icon="📊",
    layout="wide",
)


@st.cache_data(ttl=60)
def load_analytics(days: int):
    return asyncio.run(get_analytics(days))


def main():
    st.title("📊 LeadProspector Analytics")

    col1, col2 = st.columns([3, 1])
    with col2:
        days = st.selectbox("Period", [7, 14, 30, 60, 90], index=2)

    data = load_analytics(days)

    overview = data["overview"]
    funnel = data["funnel"]
    channels = data["channels"]
    templates = data["templates"]
    sources = data["sources"]
    daily = data["daily"]

    st.markdown("---")

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Total Leads", overview["total_leads"])
    with col2:
        st.metric("New This Period", overview["new_leads_period"])
    with col3:
        st.metric("Reply Rate", f"{overview['reply_rate_pct']:.1f}%")
    with col4:
        st.metric("Conversion Rate", f"{overview['conversion_rate_pct']:.1f}%")

    st.markdown("---")

    tab1, tab2, tab3, tab4, tab5 = st.tabs(["📈 Funnel", "📱 Channels", "📝 Templates", "🔍 Sources", "📅 Daily"])

    with tab1:
        st.subheader("Conversion Funnel")
        funnel_df = pd.DataFrame(funnel["funnel"])
        fig = px.funnel(funnel_df, x="count", y="stage", title="Lead Funnel")
        st.plotly_chart(fig, use_container_width=True)

        funnel_df_display = funnel_df.copy()
        funnel_df_display.columns = ["Stage", "Count"]
        st.dataframe(funnel_df_display, use_container_width=True)

    with tab2:
        st.subheader("Channel Performance")
        channels_df = pd.DataFrame([
            {
                "Channel": k,
                "Sent": v["sent"],
                "Delivered": v["delivered"],
                "Read": v["read"],
                "Replied": v["replied"],
                "Delivery Rate %": v["delivery_rate"],
                "Read Rate %": v["read_rate"],
                "Reply Rate %": v["reply_rate"],
            }
            for k, v in channels["channels"].items()
        ])
        if not channels_df.empty:
            fig = px.bar(channels_df, x="Channel", y=["Sent", "Delivered", "Read", "Replied"], barmode="group", title="Messages by Channel")
            st.plotly_chart(fig, use_container_width=True)

            fig2 = px.bar(channels_df, x="Channel", y=["Delivery Rate %", "Read Rate %", "Reply Rate %"], barmode="group", title="Channel Rates (%)")
            st.plotly_chart(fig2, use_container_width=True)

            st.dataframe(channels_df, use_container_width=True)
        else:
            st.info("No channel data yet")

    with tab3:
        st.subheader("Template Performance")
        templates_df = pd.DataFrame(templates["templates"])
        if not templates_df.empty:
            fig = px.bar(templates_df, x="template", y=["sent", "read_rate", "reply_rate"], barmode="group", title="Template Metrics")
            st.plotly_chart(fig, use_container_width=True)
            st.dataframe(templates_df, use_container_width=True)
        else:
            st.info("No template data yet")

    with tab4:
        st.subheader("Lead Sources")
        sources_df = pd.DataFrame(sources["sources"])
        if not sources_df.empty:
            fig = px.pie(sources_df, values="total", names="source", title="Leads by Source")
            st.plotly_chart(fig, use_container_width=True)

            fig2 = px.bar(sources_df, x="source", y=["reply_rate", "qualification_rate"], barmode="group", title="Source Conversion Rates")
            st.plotly_chart(fig2, use_container_width=True)

            st.dataframe(sources_df, use_container_width=True)
        else:
            st.info("No source data yet")

    with tab5:
        st.subheader("Daily Activity")
        daily_df = pd.DataFrame(daily["daily_activity"])
        if not daily_df.empty:
            daily_df["date"] = pd.to_datetime(daily_df["date"])
            fig = px.line(daily_df, x="date", y=["messages_sent", "leads_contacted"], title="Daily Activity")
            st.plotly_chart(fig, use_container_width=True)
            st.dataframe(daily_df, use_container_width=True)
        else:
            st.info("No daily data yet")

    st.markdown("---")
    st.caption(f"Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Data period: {days} days")


if __name__ == "__main__":
    main()