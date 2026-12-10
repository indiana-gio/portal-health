import plotly.express as px
import polars as pl
from datetime import datetime, timedelta, date, time
from pytz import timezone
from itertools import pairwise, dropwhile
from more_itertools import peekable
from portal_health.settings import *
import requests
import dash_bootstrap_components as dbc
from dash_extensions.enrich import html


def stack_statuses(
    df: pl.LazyFrame | pl.DataFrame, field, time_field="t", end_time_field="end_t"
):
    return df.select(
        service=pl.lit(field).alias("service"),
        status=field,
        t=time_field,
        end_t=end_time_field,
    )


def rangify(lst):
    ranges = [
        (),
    ]
    while lst:
        st = lst[0]
        p = peekable(dropwhile(lambda x: x[0] + 1 == x[1], pairwise(lst)))
        next_n = p.peek([lst[-1]])[0]
        if next_n == st:
            ranges[0] += (st,)
            lst = lst[1:]
        else:
            ranges += [(st, next_n)]
            lst = lst[lst.index(next_n) + 1 :]
    return ranges


def in_formatter(iterable, index_field="ObjectId"):
    lst = list(iterable)
    return f"{index_field} IN ({','.join([str(x) for x in lst])})"


def range_formatter(iterable, index_field="ObjectId"):
    assert len(iterable) == 2
    return f"({index_field} >= {iterable[0]} AND {index_field} <= {iterable[1]})"


def objectids_filter(ids, index_field="ObjectId"):
    ranges = rangify(ids)
    statements = []
    if ranges[0]:
        statements += [in_formatter(ranges[0], index_field)]
    statements += [range_formatter(x, index_field) for x in ranges[1:]]

    full_statement = """ 
OR """.join(statements)
    return full_statement


def long_term_fig(df: pl.LazyFrame, color_mode: bool, days):

    if not color_mode:
        color_scale = ["#AF0202", "#FF8000", "#FFCC00", "#66CC00", "#006600"]
    else:
        color_scale = ["#742881", "#eebf3d", "#006600"]

    sd = max(date.today() - timedelta(days=days), date(2026, 6, 3))
    title = f"Daily Service Health"
    subtitle = f"{sd.strftime(r'%a, %b %d %Y')} to {date.today().strftime(r'%a, %b %d %Y')} ({(date.today() - sd).days} days)"
    df = df.collect()

    figure = px.timeline(
        df.with_columns(status=1),
        x_start="start_window",
        x_end="end_window",
        y="status",
        facet_col="service",
        facet_col_wrap=2,
        color="uptime",
        labels={
            "start_window": "Start",
            "end_window": "End",
            "accessdata": "Access Data",
            "publishing": "Publishing",
            "healthcheck": "Portal Health Check",
            "federation": "Server Federation",
            "geocoder": "State Geocoder",
            "imagery": "Imagery",
            "uptime": "Uptime (%)",
            "service": "Enterprise Function",
        },
        color_continuous_scale=color_scale,
        # px.colors.diverging.RdYlGn,
        range_color=[85, 100],
        height=500,
        hover_data={"uptime": ":.2f%", "service": False},
        category_orders={
            "service": [
                "accessdata",
                "publishing",
                "healthcheck",
                "federation",
                "geocoder",
                "imagery",
            ],
        },
        title=title,
        subtitle=subtitle,
    ).update_layout(
        barcornerradius=3,
        yaxis=dict(showticklabels=False),
        xaxis_range=[
            df.select("start_window").min().item(),
            df.select("end_window").max().item(),
        ],
        yaxis_range=[0.5, 1.5],
    )
    qtd = lambda month: month % 3 if month % 3 else 3

    xaxes = sorted(
        list(filter(lambda x: "xaxis" in x, dir(figure.layout))),
        key=lambda x: min(figure.layout[x].domain),
        reverse=True,
    )
    """range_config = {
        xaxes[0]: dict(
            rangeselector=dict(
                x=0.93,
                y=1.1,
                buttons=[
                    dict(count=7, label="1w", step="day", stepmode="backward"),
                    dict(count=30, label="30d", step="day", stepmode="backward"),
                    dict(
                        count=qtd(date.today().month),
                        label="QTD",
                        step="month",
                        stepmode="todate",
                    ),
                    dict(
                        count=(date.today() - sd).days,
                        label="90d",
                        step="day",
                        stepmode="backward",
                    ),
                ],
            )
        )
    }"""
    # figure.update_layout(**range_config)

    

    uptime_agg = (
        df.lazy()
        .group_by("service")
        .agg(pl.mean("uptime"))
        .collect()
        .to_dict(as_series=False)
    )

    figure.for_each_annotation(
        lambda a: a.update(
            text=f"{a.text.split('=')[-1].capitalize()} Uptime: ─── {round(uptime_agg['uptime'][uptime_agg['service'].index(a.text.split('=')[-1])], 2)}<sup>%</sup> ───"
        )
    )

    return figure


def uptime_graph(dataframe: pl.LazyFrame, d: date, color_mode: bool):

    if not color_mode:
        color_scale = ["#AF0202", "#FF8000", "#FFCC00", "#66CC00", "#006600"]
    else:
        color_scale =["#742881", "#eebf3d", "#006600"]
    title = (
        "Portal Health (Last 24 hours)"
        if d == date.today()
        else f"Portal Health ({d.strftime(r'%a %d %b %Y')})"
    )

    df = dataframe.with_columns(status=1).collect()

    figure = px.timeline(
        df,
        x_start="start_window",
        x_end="end_window",
        y="status",
        facet_col="service",
        facet_col_wrap=1,
        facet_col_spacing=0.01,
        facet_row_spacing=0.03,
        color="uptime",
        labels={
            "start_window": "Start",
            "end_window": "End",
            "accessdata": "Access Data",
            "publishing": "Publishing",
            "healthcheck": "Portal Health Check",
            "federation": "Server Federation",
            "geocoder": "State Geocoder",
            "imagery": "Imagery",
            "uptime": "Uptime (%)",
            "service": "Enterprise Function",
        },
        color_continuous_scale=color_scale,
        # px.colors.diverging.RdYlGn,
        range_color=[50, 100],
        height=700,
        range_y=[0.5, 1.5],
        hover_data={"uptime": ":.2f%", "service": False},
        category_orders={
            "service": [
                "accessdata",
                "publishing",
                "healthcheck",
                "federation",
                "geocoder",
                "imagery",
            ],
        },
        title=title,
        subtitle="Updated every 3 minutes. Working hours highlighted.",
    ).update_layout(
        barcornerradius=3,
        margin=dict(b=1),
    )

    vrect_props = dict(
        line_width=0.5,
        annotation_text="Off Hours",
        annotation_font_size=12,
        annotation_font_color="white",
        annotation_bordercolor="#070707",
        annotation_borderwidth=1,
        annotation_borderpad=2,
        annotation_bgcolor="#4d4d4d",
        annotation_opacity=0.9,
    )
    if d == date.today():
        sw1, ew1 = (
            datetime.combine(d - timedelta(days=1), time(hour=17)),
            datetime.combine(d, time(hour=8)),
        )
        sw2, ew2 = (
            datetime.combine(d, time(hour=17)),
            datetime.combine(d, time(hour=23, minute=59, second=59)),
        )
        figure.add_vrect(sw1, ew1, annotation_position="top right", **vrect_props)
        figure.add_vrect(sw2, ew2, annotation_position="top left", **vrect_props)
    else:
        sw1, ew1 = datetime.combine(d, time(hour=0)), datetime.combine(d, time(hour=8))
        sw2, ew2 = (
            datetime.combine(d, time(hour=17)),
            datetime.combine(d, time(hour=23, minute=59, second=59)),
        )
        figure.add_vrect(sw1, ew1, annotation_position="top right", **vrect_props)
        figure.add_vrect(sw2, ew2, annotation_position="top left", **vrect_props)

    figure.update_layout(
        xaxis_range=[
            df.select(pl.min("start_window")).item(),
            df.select(pl.max("end_window")).item(),
        ]
    )
    figure.for_each_annotation(
        lambda a: a.update(
            text=f"{a.text.split('=')[-1].capitalize()}"
            if a.text != "Off Hours"
            else "Off Hours"
        )
    )

    if d == date.today():
        t = min(
            datetime.now(tz=timezone("America/Indianapolis")),
            dataframe.select(pl.max("end_window")).collect().item(),
        )
        latest_status = (
            dataframe.sort("start_window", descending=True)
            .head(6)
            .select(
                "service",
                status=pl.when(pl.col("uptime") <= 50)
                .then(0)
                .when(pl.col("uptime") < 100)
                .then(1)
                .otherwise(2),
            )
            .collect()
            .to_dict(as_series=False)
        )

        status_ref = {
            latest_status["service"][i]: latest_status["status"][i]
            for i in range(len(latest_status["service"]))
        }
        symbols = {
            0: dict(text="✗", font=dict(size=24, color="#e74c3c")),
            1: dict(text="‼", font=dict(color="#f39c12", size=24)),
            2: dict(text="✔", font=dict(color="#18bc9c", size=24)),
        }

        # Sort yaxes objects by the order that they appear rather than the order that they generate
        yaxes = sorted(
            list(filter(lambda x: "yaxis" in x, dir(figure.layout))),
            key=lambda x: min(figure.layout[x].domain),
            reverse=True,
        )
        measures = [
            "accessdata",
            "publishing",
            "healthcheck",
            "federation",
            "geocoder",
            "imagery",
        ]
        for p in range(len(yaxes)):
            figure.update_xaxes(domain=[0, 0.96], row=p + 1)
            figure.add_annotation(
                x=0.995,
                y=((sum(figure.layout[yaxes[p]].domain) / 2) - 0.0375) * 1.085,
                xref="paper",
                yref="paper",
                showarrow=False,
                **symbols[status_ref[measures[p]]],
            )
    return figure


def navbar_color(df: pl.LazyFrame, d):
    if d == date.today():
        latest = df.sort("start_window", descending=True).slice(0, 6)
        any_down = latest.select((pl.col("uptime") < 99).any()).collect().item()
        if any_down:
            return "danger"

    pct_down = df.select(pl.col("uptime").sum() / pl.len()).collect().item() <= 95

    return "warning" if pct_down else "success"

def get_incidents():
    starting_t = date.today() - timedelta(days=INCIDENT_DAYS)
    response = requests.get(
        OUTAGE_LAYER + "/query",
        params={
            "where": f"untitled_question_1 >= timestamp '{starting_t.strftime(r'%Y-%m-%d %H:%M:%S')}' AND visible = 1",
            "outFields": "untitled_question_1,impacted_services,report_origin,resolution_time,resolution_method,resolution_notes,status,EditDate,CreationDate",
            "f": "json",
        },
    )

    response.raise_for_status()
    d_info = response.json()
    features = d_info.get("features")
    return features

def incident_cards():

    features = get_incidents()

    if features is None:
        return [
            html.H3(
                f"Incidents resolved in the last {INCIDENT_DAYS} days",
                className="text-start display-5",
            ),
            html.P(
                [
                    html.I(className="bi bi-check-circle-fill text-success"),
                    "   No incidents reported",
                ],
                className="h2 text-center",
            ),
        ]

    df = pl.DataFrame(features)
    time_cols = pl.col("untitled_question_1", "resolution_time", "EditDate")
    df_dict = (
        df.select(pl.col("attributes").struct.unnest())
        .with_columns(
            pl.from_epoch(time_cols, "ms").dt.convert_time_zone("America/Indianapolis")
        )
        .with_columns(reported_time="untitled_question_1")
        .sort("reported_time", descending=True)
        .to_dict()
    )

    cards = [row_to_card(df_dict, i) for i in range(df.height)]
    return [
        
        html.H3(
            f"Incidents resolved in the last {INCIDENT_DAYS} days",
            className="text-start display-5",
        ),
        html.P(html.Mark(["Incidents are server events that cause broad or long",
        " lasting degredation of enterprise availability.",
        " An incident is created when a user reports an outage to the IGIO, or detected automatically by ",
        "the health check system. The healthcheck system will open an incident if three or more services fail at the same time or if a service",
        " fails for over 30 consecutive minutes",
        ])),
        html.Br(),
        html.P(html.Mark("The IGIO updates the status of incidents as they are being worked on. When an incident is acknowledged, the status is advanced to  'Investigating'. When the cause has been identified and the fix is in process, the status is advanced to 'Performing Fix.' When availability is restored, the status is advanced to 'Resolved'."))
    ] + cards


def row_to_card(outages, row):
    status = outages["status"][row]
    border = (
        "border-success"
        if status == "Resolved"
        else "border-danger"
        if status == "Submitted"
        else "border-warning"
    )
    icon = (
        "bi bi-check-circle-fill text-success"
        if status == "Resolved"
        else "bi bi-x-octagon-fill text-danger"
        if status == "Submitted"
        else "bi bi-exclamation-triangle-fill text-warning"
    )
    title = "Resolved Incident" if status == "Resolved" else "Open Incident"
    impacted_services = ", ".join(
        outages["impacted_services"][row].split(",")
    )  # make uppercase with bootstrap text utils

    stage = [
        dbc.Badge("Submitted", class_name="bg-danger fs-6 fw-light")
        if status == "Submitted"
        else html.P("Submitted", className=""),
        dbc.Badge("Investigating", class_name="bg-warning fs-6 fw-light")
        if status == "Investigating"
        else html.P("Investigating", className=""),
        dbc.Badge("Performing Fix", class_name="bg-warning fs-6 fw-light")
        if status == "Performing Fix"
        else html.P("Performing Fix", className=""),
        dbc.Badge("Resolved", class_name="bg-success fs-6 fw-light")
        if status == "Resolved"
        else html.P("Resolved", className=""),
    ]
    resolved_t = outages["resolution_time"][row]
    resolved_note = resolved_t.strftime(r"%m/%d, %I:%M %p") if resolved_t else "N/A"

    notes = (
        [html.Br(), "Notes: " + outages["resolution_notes"][row]]
        if outages["resolution_notes"][row]
        else []
    )

    duration = (
        resolved_t - outages["untitled_question_1"][row]
        if resolved_t
        else datetime.now(tz = timezone('America/Indianapolis')) - outages["untitled_question_1"][row]
    )

    if duration.total_seconds() >= 3600:
        duration_note = f"{int(duration.total_seconds() // 3600)}h {int(duration.total_seconds() % 3600 // 60)}m"
    else:
        duration_note = f"{int(duration.total_seconds() % 3600 // 60)}m"

    card_content = [
        dbc.Row(
            [
                dbc.Col([html.H4([title], className="card-title")]),
                dbc.Col(dbc.Badge(duration_note, className="fw-light", color="info")),
            ],
            justify="between",
        ),
        html.P(
            [
                f"Impacted services: {impacted_services}",
            ]
            + notes
        ),
        dbc.Row(
            [
                dbc.Col(
                    [
                        html.P(
                            [
                                f"Report source: {outages['report_origin'][row]}",
                                html.Br(),
                                f"Resolution reason: {outages['resolution_method'][row]}",
                            ],
                            className="small fw-light",
                        )
                    ]
                ),
                dbc.Col(
                    [
                        html.P(
                            [
                                f"Reported: {outages['reported_time'][row].strftime(r'%m/%d, %I:%M %p')}",
                                html.Br(),
                                f"Resolved: {resolved_note}",
                                html.Br(),
                                f"Last Update: {outages['EditDate'][row].strftime(r'%m/%d, %I:%M %p')}",
                            ],
                            className="small fw-light ",
                        ),
                    ],
                    align="start",
                    class_name="text-start",
                ),
            ]
        ),
    ]
    card = dbc.Card(
        [
            dbc.Row(
                [
                    dbc.Col(
                        [html.H1(html.I(className=icon + " text-center"))],
                        sm=2,
                        align="center",
                    ),
                    dbc.Col(card_content, sm=8, class_name="bg-light text-start p-3"),
                    dbc.Col(stage, sm=2),
                ],
                class_name=f"g-0 border border-2 {border} rounded-1 text-center shadow",
                align="center",
            )
        ]
    )
    return dbc.Col(card, md=12)


if __name__ == "__main__":
    incident_cards()
