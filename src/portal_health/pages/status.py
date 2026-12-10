import dash
from dash_extensions.enrich import (
    DashProxy,
    Input,
    Output,
    Serverside,
    ServersideOutputTransform,
    State,
    dcc,
    html,
    callback,
    clientside_callback,
    PreventUpdate,
    TriggerTransform,
    Trigger,
)
import os
import dash_bootstrap_components as dbc
import polars as pl
import polars_st as st
from datetime import datetime, timedelta, date
from requests import get
import io
from pytz import timezone
from itertools import batched
import toml
from pathlib import Path

from portal_health.figures import (
    stack_statuses,
    uptime_graph,
    long_term_fig,
    navbar_color,
    objectids_filter,
    incident_cards,
)
from portal_health.settings import *

dash.register_page(__name__, path = "/")

with open(Path(__file__).parent.parent.parent.parent / "pyproject.toml", "r") as f:
    pyproj = toml.load(f)

VERSION = pyproj.get("project").get("version")
APP_DATE = datetime.fromtimestamp(os.path.getatime(Path(__file__).parent.parent.parent.parent / "pyproject.toml"))

PRODUCTION_PORT = 8080

# STATUS_LAYER = "https://services2.arcgis.com/DXfJ1UFKElRbbqT4/arcgis/rest/services/Portal_Status_Dev/FeatureServer/0/query"
"""
=====================================================================
                            Layout
=====================================================================
"""

agols = {
    "INGOV": ["https://ingov.maps.arcgis.com", "info"],
    "IndianaMap": ["https://inmap.maps.arcgis.com", "info"],
    "IndoorGIS": ["https://ingov-indoor.maps.arcgis.com", "info"],
    "DNR": ["https://indnr.maps.arcgis.com", "secondary"],
    "IDEM": ["https://indianadem.maps.arcgis.com/", "secondary"],
    "IEDC": ["https://iedc.maps.arcgis.com", "secondary"],
    "ISDH": ["https://isdh.maps.arcgis.com", "secondary"],
    "FSSA": ["https://infssa.maps.arcgis.com/", "secondary"],
    "LSA": ["https://lsa.maps.arcgis.com/", "secondary"],
}
agol_btns = [
    dbc.Col(
        [
            html.A(k, href=v[0], className=f"btn btn-{v[1]}"),
        ]
    )
    for k, v in agols.items()
]



def layout(year = None, month = None, day = None):
    nav_to_date = date.fromisoformat(f"{year}-{month.zfill(2)}-{day.zfill(2)}") if all([year, month, day]) else None
    return [
        dcc.Location(id="url", refresh="callback-nav"),
        dcc.Store(id="today", data=None),
        dcc.Store(id="blank", data=None),
        dcc.Store(id='override-date', data= nav_to_date),
        dbc.NavbarSimple(
            [
                dbc.NavItem(
                    dbc.Button(
                        [
                            html.P(
                                [html.I(className="bi bi-info-circle"), " About"],
                                className="fs-5",
                                style={"margin-bottom": 0},
                            ),
                        ],
                        id="about-open",
                        color="info",
                        outline=False,
                        n_clicks=0,
                    )
                ),
                dbc.NavItem([
                        dbc.Switch(id='color-mode', value = False, 
                            persistence = True, label = [html.I(className="bi bi-palette"), ' Color Mode'],
                            className="ms-6 text-center align-middle fs-5 ps-6 pe-2 mb-0 mt-2 text-dark",
                            style = {'margin-left': "0.5rem"}) 
                    ],
                    class_name= "border border-1 border-info rounded", 
                    style = {'margin-left': "1rem"}),
                dbc.NavItem([
                    html.A([
                        dbc.Button(html.P([html.I(className = "bi bi-rss"), " Incident RSS"],
                                className = "fs-5 text-dark", style={"margin-bottom": 0}),
                            color = "info",
                            outline = True,
                        ),   
                    ],
                    href = '/status/incidents.rss'   
                )
                ]),
                dbc.Offcanvas(
                    [
                        dbc.Container(
                            [
                                html.H2("About"),
                                html.P(
                                    [
                                        "This dashboard is part of the ",
                                        html.Strong(
                                            "Indiana Geographic Information Office"
                                        ),
                                        "'s (IGIO) ongoing efforts to improve the reliability of the State of Indiana's (SOI) ArcGIS Enterprise deployment.",
                                    ]
                                ),
                                html.P(
                                    "The IGIO's GIS infrastructure includes several platforms, some of which are managed by partners. Reliability and change management information for those services are published from the service provider directly."
                                ),
                                html.P(
                                    "All instances of ArcGIS Online are managed by ESRI and are subject to their availability and update cycle."
                                ),
                                html.H2("IGIO managed services"),
                                html.Ul(
                                    [
                                        html.Li("ArcGIS Enterprise"),
                                        html.Li(
                                            "State of Indiana Geocoder (from IGIO Data Harvest data)"
                                        ),
                                        html.Li(
                                            "ArcGIS Dedicated Imagery Server (IGIO-collected imagery)"
                                        ),
                                    ]
                                ),
                                html.H3("Portal Status"),
                                html.P(
                                    "The IGIO runs an automated health check system to monitor the performance of our managed services. Every 3 minutes, a script runs and checks each enterprise function. If a function fails three times, then it is marked as unavailable until a successful health check occurs. The results are logged to a feature class in the InGov ArcGIS Online instance, which is the data source for the visualizations in this report. Downtime may indicate that a service is totally unavailable or that the service quality is degraded below a certain standard of responsiveness."
                                ),
                                html.P(
                                    "The IGIO monitors the status of our services to proactively intervene and prevent extended outages. We still greatly appreciate user reports of degraded service, which can be made to the IGIO Operations team via email."
                                ),
                                html.P(
                                    html.A(
                                        "Report Issue",
                                        href="mailto:gissupport@iot.in.gov",
                                        className="btn btn-outline-danger",
                                    )
                                ),
                                html.P(
                                    [
                                        "To learn more about the IGIO's Enterprise system, including about its infrastructure and governance, please go to ",
                                        html.A(
                                            "gis.gio.in.gov", href="https://gis.gio.in.gov"
                                        ),
                                    ]
                                ),
                            ],
                            fluid="md",
                        ),
                    ],
                    id="about-offcanvas",
                    is_open=False,
                    placement="start",
                    class_name="w-50 bg-body-secondary",
                ),
            ],
            brand=[
                html.Img(
                    src=dash.get_asset_url("igio-logo-thumb.png"), style=dict(height=50),
                    alt= "Indiana Geographic Information Office logo"
                ),
                " gisdata.in.gov Portal Status",
            ],
            brand_href="https://gisdata.in.gov",
            brand_external_link = True,
            color="success",
            dark=False,
            id="nav-bar",
            sticky="top",
            class_name="shadow p5",
            
        ),
        dcc.Interval("poll-interval", interval=2 * 1000 * 60, n_intervals=0),
        dbc.Container(
            [
                dbc.Row(
                    [
                        dbc.Col(
                            [
                                dbc.Row(
                                    [
                                        dbc.Col(
                                            [
                                                html.H2(
                                                    html.Strong(
                                                        "ArcGIS Enterprise (IGIO Managed)"
                                                    ),
                                                    className="display-5 text-center",
                                                ),
                                                html.Hr(),
                                            ],
                                            md=12,
                                        ),
                                        dbc.Col([
                                            html.P(html.Mark([
                                                html.B("Enterprise Health Checks:", className='fs-5'),
                                                " The IGIO health check system tests each enterprise function. If the test fails "
                                                "three times in a row, that service is marked as failed. A failure may indicated some instability ",
                                                "while the site remains largely usable. It may also indicate a full outage. ",
                                                "To get a full picture of site availability, consult this graph alongside the ",
                                                "incident tracker below, and feel free to ",
                                                html.A("report issues to the IGIO", href="mailto:gissupport@iot.in.gov")])
                                            )
                                        ], md=12),
                                        dbc.Col(
                                            [
                                                dcc.DatePickerSingle(
                                                    #date=nav_to_date if nav_to_date else date.today(),
                                                    #date = date.today(),
                                                    min_date_allowed=date(2026, 6, 3),
                                                    max_date_allowed=date.today()
                                                    + timedelta(days=1),
                                                    first_day_of_week=1,
                                                    id="date-picker",
                                                ),
                                            ]
                                        ),
                                        dbc.Col(
                                            dbc.ButtonGroup(
                                                [
                                                    dbc.Button(
                                                        [html.I(
                                                            className="bi bi-arrow-left"
                                                        ), "Previous"],
                                                        id="prev",
                                                        color="info",
                                                        value = 'previous day',
                                                        
                                                    ),
                                                    dbc.Button(
                                                        [html.I(className="bi bi-house"), "Today"],
                                                        id="home",
                                                        outline=True,
                                                        color="success",
                                                        value='home'
                                                    ),
                                                    dbc.Button([
                                                        html.I(
                                                            className="bi bi-arrow-right"
                                                        ), "Next"],
                                                        id="next",
                                                        color="info",
                                                        value = "next day",
                                                    ),
                                                ],
                                                size="sm",
                                            )
                                        ),
                                        dbc.Col(
                                            [
                                                dbc.Badge(id="last-healthcheck", color = 'info'),
                                            ]
                                        ),
                                        dbc.Col([dbc.Badge(id="last-poll", color='info')]),
                                        dbc.Col(
                                            dbc.Button(
                                                id="live-indicator",
                                                outline=True,
                                                color="info",
                                            )
                                        ),
                                    ],
                                    align="center",
                                    justify="end",
                                    className="p-3",
                                ),
                                
                                dbc.Col(
                                    [
                                        # uptime graph block
                                        dbc.Col([
                                            dcc.Loading(
                                                dcc.Graph(id="uptime-graph-component"),
                                                id="uptime-graph",
                                                custom_spinner=dbc.Spinner(
                                                    color="info",
                                                    size="lg",
                                                    spinner_style={
                                                        "width": "5rem",
                                                        "height": "5rem",
                                                    },
                                                ),
                                                overlay_style={
                                                    "visibility": "visible",
                                                    "filter": "blur(1px)",
                                                },
                                            )
                                        ]),
                                    ],
                                    md=12
                                ),
                                dbc.Col(
                                    [
                                dbc.Col([ 
                                        html.Div(
                                            dbc.RadioItems(
                                                options = [{"label": x, "value": y} for x,y in [
                                                    ("7d", 1),
                                                    ("30d", 2),
                                                    ("QTD", 3),
                                                    ("90d", 4)
                                                ]],
                                                value = 2,
                                                className = 'btn-group',
                                                inputClassName="btn-check",
                                                labelClassName = 'btn btn-outline-info', 
                                                labelCheckedClassName="active",
                                                id = 'uptime-agg-windows',
                                                persistence = True,
                                            ), className = "radio-group",
                                            style = {'position': 'relative', "top": "75px", 'left': "calc(100% - 235px)", "zIndex": 1019}
                                        ),   
                                        dcc.Loading(
                                            dcc.Graph(id="long-term-health"),
                                            custom_spinner=dbc.Spinner(
                                                color="info",
                                                size="lg",
                                                spinner_style={
                                                    "width": "5rem",
                                                    "height": "5rem",
                                                },
                                            ),
                                            overlay_style={
                                                "visibility": "visible",
                                                "filter": "blur(1px)",
                                            },
                                        ),
                                        html.Hr(),
                                        ]), #/col     
                                    ]
                                ),
                                dbc.Col(
                                    dcc.Loading(
                                        dbc.Row(
                                            [   
                                                html.H3(
                                                    f"Incidents resolved in the last {INCIDENT_DAYS} days",
                                                    className="text-start display-6",
                                                )
                                            ],
                                            id="incident-cards",
                                            class_name="p-3 g-3 overflow-y-auto",
                                            style={"max-height": 750},
                                        ),
                                        custom_spinner=dbc.Spinner(
                                            color="info",
                                            size="lg",
                                            spinner_style={
                                                "width": "5rem",
                                                "height": "5rem",
                                            },
                                        ),
                                        overlay_style={
                                            "visibility": "visible",
                                            "filter": "blur(1px)",
                                        },
                                    ), 
                                ), 
                            ],
                            lg=7,
                            className="border",
                        ),
                        dbc.Col(
                            [
                                dbc.Row(
                                    [
                                        dbc.Col(
                                            [
                                                html.H2(
                                                    html.Strong(
                                                        "ArcGIS Online (ESRI Managed)"
                                                    ),
                                                    className="display-5 text-center",
                                                ),
                                            ],
                                            md=12,
                                        ),
                                        *agol_btns,
                                        dbc.Col(
                                            [
                                                html.Hr(),
                                                html.Embed(
                                                    src="https://status.arcgis.com/",
                                                    width="100%",
                                                    height=2100,
                                                ),
                                            ],
                                            md=12,
                                        ),
                                    ],
                                    className="py-1",
                                    justify="start",
                                )
                            ],
                            lg=5,
                            className="border",
                        ),
                    ]
                ),
            ],
            fluid=True,
        ),
        html.Footer(
            [
                dbc.Container(
                    [
                        dbc.Row(
                            [
                                dbc.Col(
                                    [
                                        html.Img(
                                            src=dash.get_asset_url("igio-logo-thumb.png"),
                                            height=75,
                                            alt= "Indiana Geographic Information Office logo"
                                        ),
                                        html.Hr(),
                                    ],
                                    lg=12,
                                ),
                                dbc.Col(
                                    [
                                        html.H4("About Us", className=""),
                                        html.A(
                                            "Indiana GIS Public Page",
                                            href="https://gio.in.gov",
                                            className="link-primary link-offset-1 link-underline-opacity-25 link-underline-opacity-100-hover",
                                            target = "_blank",
                                        ),
                                        html.Br(),
                                        html.A(
                                            "Contact Us",
                                            href="mailto:GIOsupport@iot.in.gov",
                                            className="link-primary link-offset-1 link-underline-opacity-25 link-underline-opacity-100-hover",
                                            target = "_blank",
                                        ),
                                        html.Br(),
                                        html.A(
                                            "IGIO Staff Directory",
                                            href="https://www.in.gov/gis/contact-the-igio/",
                                            className="link-primary link-offset-1 link-underline-opacity-25 link-underline-opacity-100-hover",
                                            target = "_blank",
                                        ),
                                        html.P(
                                            [
                                                f"Dashboard v{VERSION} {APP_DATE.strftime(r"%B %e, %Y")}",
                                                html.Br(),
                                                f"© {date.today().year}, Indiana Geographic Information Office",
                                            ],
                                            className="",
                                        ),
                                    ]
                                ),
                                dbc.Col(
                                    [
                                        html.H4(
                                            "IGIO Operations", className=""
                                        ),
                                        html.A(
                                            "Operations Home Page",
                                            href="https://gis.gio.in.gov/",
                                            className="link-primary link-offset-1 link-underline-opacity-25 link-underline-opacity-100-hover",
                                            target = "_blank",                                
                                        ),
                                        html.Br(),
                                        html.A(
                                            "Report Issue with ArcGIS Enterprise",
                                            href="mailto:GISSupport@iot.in.gov",
                                            className="link-primary link-offset-1 link-underline-opacity-25 link-underline-opacity-100-hover",
                                            target = "_blank",
                                        ),
                                        html.Br(),
                                        html.A(
                                            "Feedback on this dashboard",
                                            href="mailto:timclark@iot.in.gov",
                                            className="link-primary link-offset-1 link-underline-opacity-25 link-underline-opacity-100-hover",
                                            target = "_blank",
                                        ),
                                        html.Br(),
                                        html.A(
                                            "ArcGIS Enterprise Documentation (11.5)",
                                            href="https://enterprise.arcgis.com/en/portal/11.5/use/get-started-portal.htm",
                                            className="link-primary link-offset-1 link-underline-opacity-25 link-underline-opacity-100-hover",
                                            target = "_blank",
                                        ),
                                    ]
                                ),
                                dbc.Col(
                                    [
                                        html.H4(
                                            "IGIO Programs", className=""
                                        ),
                                        html.A("IndianaMap", href="https://indianamap.org",
                                            className="link-primary link-offset-1 link-underline-opacity-25 link-underline-opacity-100-hover",
                                            target = "_blank",
                                        ),
                                        html.Br(),
                                        html.A(
                                            "Imagery", href="https://imagery.gio.in.gov/",
                                            className="link-primary link-offset-1 link-underline-opacity-25 link-underline-opacity-100-hover",
                                            target = "_blank",
                                        ),
                                        html.Br(),
                                        html.A(
                                            "Elevation",
                                            href="https://elevation.gio.in.gov/",
                                            className="link-primary link-offset-1 link-underline-opacity-25 link-underline-opacity-100-hover",
                                            target = "_blank",
                                        ),
                                        html.Br(),
                                        html.A(
                                            "IN County Data Harvest",
                                            href="https://data-harvest-ingov.hub.arcgis.com/",
                                            className="link-primary link-offset-1 link-underline-opacity-25 link-underline-opacity-100-hover",
                                            target = "_blank",
                                        ),
                                        html.Br(),
                                        html.A(
                                            "Geocoder",
                                            href="https://gis.gio.in.gov/pages/state-geocoder",
                                            className="link-primary link-offset-1 link-underline-opacity-25 link-underline-opacity-100-hover",
                                            target = "_blank",
                                        ),
                                    ]
                                ),
                            ],
                            class_name="py-1 px-5 g-5 bg-body-secondary",
                        ),
                        dbc.Row([
                            dbc.Col([
                                html.P([
                                    html.I(className = "bi bi-rss"), " ",
                                    html.A(["Subscribe to the server incident RSS feed"], href = "/status/incidents.rss")
                                ], className = "text-dark text-center"
                                )
                            ])
                        ], className = 'align-content-center')
                    ],
                    fluid=True,
                    class_name="p-5 bg-body-secondary",
                )
            ],
            className="bd-footer",
        ),
    ]

"""
=====================================================================
                            Callbacks
=====================================================================
"""

@callback(
    Output("about-offcanvas", "is_open"),
    Input("about-open", "n_clicks"),
    State("about-offcanvas", "is_open"),
)
def open_about(click, open):
    if click:
        return not open
    return open


@callback(
    Output("long-term-health", "figure", allow_duplicate=True),
    Input('color-mode', 'value'),
    Input("uptime-agg-windows", "value"),
    Trigger("today", "data")
)
def long_term_health(color_mode, window):
    qtd_start = datetime(date.today().year, 
            next(filter(lambda x: date.today().month >= x, [10,7,4,1])), 
            1) 
    
    window_lengths = {1: 7, 2: 30, 3: (datetime.today() - qtd_start).days, 4: 90}
    
    end_d = date.today()
    start_d = max(date(2026, 6, 3), end_d - timedelta(days=window_lengths[window]))
    url = STATUS_LAYER
    all_ids = (
        get(
            url,
            params={
                "where": f"""formatteddate >= timestamp '{start_d.strftime(r"%Y-%m-%d %H:%M:%S")}'""",
                "outFields": "*",
                "f": "geojson",
                "returnIdsOnly": True,
            },
        )
        .json()
        .get("properties") 
        .get("objectIds")
    )

    results = []
    for batch in batched(all_ids, 2000):
        where_statement = objectids_filter(batch, "OBJECTID")
        params = {"where": where_statement, "f": "geoJSON", "outFields": "*"}
        response = get(url, params=params)
        results += [st.read_file(io.StringIO(response.text)).lazy()]

    df = pl.concat(results, how="vertical")

    services = pl.col(
        "accessdata", "publishing", "healthcheck", "federation", "geocoder", "imagery"
    )

    time_exp = pl.from_epoch(
        pl.col("formatteddate"), time_unit="ms"
    ).dt.convert_time_zone("America/Indianapolis")
    dataframe = (
        df.with_columns(
            t=time_exp,
            end_t=time_exp.shift(-1, fill_value=time_exp.max() + timedelta(minutes=1)),
        )
        .sort("t")
        .with_columns(services.forward_fill().backward_fill())
    )
    uptime = pl.concat(
        [
            stack_statuses(dataframe, "accessdata"),
            stack_statuses(dataframe, "publishing"),
            stack_statuses(dataframe, "federation"),
            stack_statuses(dataframe, "healthcheck"),
            stack_statuses(dataframe, "geocoder"),
            stack_statuses(dataframe, "imagery"),
        ],
        how="vertical",
    ).with_columns(
        pl.when(pl.col("status") == "OK").then(True).otherwise(False).alias("status"),
    )
    df = (
        uptime.select(
            start_window=pl.datetime_range(start_d, end_d, interval="1d"),
            end_window=pl.datetime_range(
                start_d + timedelta(days=1), end_d + timedelta(days=1), interval="1d"
            ),
        )
        .with_columns(
            pl.col("start_window", "end_window").dt.replace_time_zone(
                "America/Indianapolis"
            )
        )
        .join_where(
            uptime,
            (pl.col("start_window") <= pl.col("end_t"))
            & (pl.col("end_window") >= pl.col("t")),
        )
        .group_by("service", "start_window", "end_window")
        .agg(
            uptime=(
                (
                    1
                    - (
                        (
                            pl.concat_list("end_window", "end_t").list.min()
                            - pl.concat_list("start_window", "t").list.max()
                        ).cast(pl.Int64)
                        * ~pl.col("status")
                    ).sum()
                    / (24 * 60 * 60 * 1_000_000)
                ).round(4)
                * 100
            ),
            statuses=pl.col("status"),
        )
    )

    return long_term_fig(df, color_mode, window_lengths[window])


"""@callback(
    Output('long-term-health', "figure", allow_duplicate=True),
    Input('long-term-health', 'relayoutData'),
    State('long-term-health', 'figure')
)
def uptime_pct(data, figure):
    with open('output.json', 'w') as f:
        import json 
        json.dump(figure, f)
    if data is None:
        raise PreventUpdate
    print(figure.data)
    return figure
"""


@callback(
    Output("uptime-graph", "children"),
    Output("last-healthcheck", "children"),
    Output("nav-bar", "color"),
    Input("date-picker", "date"),
    State('color-mode', 'value')
)
def uptime(d, color_mode):
    if not d: 
        raise PreventUpdate
    d = date.fromisoformat(d)
    if d == date.today():
        sd = datetime.now(timezone("utc")) - timedelta(days=1, minutes=30)
        ed = datetime.now(timezone("utc")) + timedelta(minutes=30)
    else:
        offset = timezone("America/Indianapolis").utcoffset(datetime.now())
        sd = datetime(d.year, d.month, d.day, 0, 0) - timedelta(minutes=20) - offset
        ed = sd + timedelta(days=1, minutes=20)

    response = get(
        STATUS_LAYER,
        params={
            "where": f"""formatteddate >= timestamp '{sd.strftime(r"%Y-%m-%d %H:%M:%S")}' 
            AND formatteddate <= timestamp '{ed.strftime(r"%Y-%m-%d %H:%M:%S")}'""",
            "outFields": "*",
            "f": "geojson",
        },
    )
    response.raise_for_status()

    content = io.StringIO(response.text)

    df = st.read_file(content)

    # if no health checks on a day, fall back to error message
    if df.height == 0:
        graph = html.H1(
            "⚠️ Health data not available for this date", className="text-center lh-lg"
        )
        return graph, "Last healthcheck: N/A", "success"

    services = pl.col(
        "accessdata", "publishing", "healthcheck", "federation", "geocoder", "imagery"
    )
    df = df.lazy()
    time_exp = pl.from_epoch(
        pl.col("formatteddate"), time_unit="ms"
    ).dt.convert_time_zone("America/Indianapolis")
    dataframe = (
        df.with_columns(
            t=time_exp,
            end_t=time_exp.shift(-1, fill_value=time_exp.max() + timedelta(minutes=1)),
        )
        .sort("t")
        .with_columns(services.forward_fill().backward_fill())
    )
    uptime = pl.concat(
        [
            stack_statuses(dataframe, "accessdata"),
            stack_statuses(dataframe, "publishing"),
            stack_statuses(dataframe, "federation"),
            stack_statuses(dataframe, "healthcheck"),
            stack_statuses(dataframe, "geocoder"),
            stack_statuses(dataframe, "imagery"),
        ],
        how="vertical",
    ).with_columns(
        pl.when(pl.col("status") == "OK").then(True).otherwise(False).alias("status"),
    )

    df = (
        uptime.select(
            start_window=pl.datetime_range(
                pl.min("t").dt.round("15m") + timedelta(minutes=15),
                pl.max("t").dt.round("15m"),
                interval="15m",
            ),
            end_window=pl.datetime_range(
                pl.min("t").dt.round("15m") + timedelta(minutes=15),
                pl.max("t").dt.round("15m"),
                interval="15m",
            )
            + timedelta(minutes=15),
        )
        .join_where(
            uptime,
            (pl.col("start_window") <= pl.col("end_t"))
            & (pl.col("end_window") >= pl.col("t")),
        )
        .group_by("service", "start_window", "end_window")
        .agg(
            uptime=(
                1
                - (
                    (
                        (
                            pl.concat_list("end_window", "end_t").list.min()
                            - pl.concat_list("start_window", "t").list.max()
                        ).cast(pl.Int64)
                        * ~pl.col("status")
                    ).sum()
                    / (15 * 60 * 1_000_000)
                )
            ).round(4)
            * 100,
            statuses=pl.col("status"),
        )
    )
    fig, color = uptime_graph(df, d, color_mode), navbar_color(df, d)

    update_ts = uptime.select(pl.max("t")).collect().item()

    graph = dcc.Graph(id="uptime-graph-component", figure=fig)

    return graph, [f"Last healtcheck:", html.Br(), f"{update_ts.strftime('%I:%M %p')}"], color


clientside_callback(
    """function(banner_color) {
        if (banner_color === 'danger') {
            document.title = '‼️ IGIO Enterprise Status';    
        }
        else {
            document.title = 'IGIO Enterprise Status';
        }
        return 1;
    }""",
    Output("blank", "data"),
    Input("nav-bar", "color"),
)

"""@callback(
    Output("date-picker", "date", allow_duplicate=True),
    Input('color-mode', 'value'),
    State("date-picker", "date"),
    prevent_intial_call = True
)
def toggle_color(color, d):
    return d"""

@callback(
    Output("date-picker", "date", allow_duplicate=True),
    Input("prev", "n_clicks"),
    State("date-picker", "date"),
    prevent_initial_call=True,
)
def prev_day(nclick, d):
    return (
        date.fromisoformat(d) - timedelta(days=1)
        if date.fromisoformat(d) >= date(2026, 6, 3)
        else date(2026, 6, 3)
    )


@callback(
    Output("date-picker", "date", allow_duplicate=True),
    Input("next", "n_clicks"),
    State("date-picker", "date"),
    prevent_initial_call=True,
)
def next_day(nclick, d):
    return (
        date.fromisoformat(d) + timedelta(days=1)
        if date.fromisoformat(d) < date.today()
        else date.today()
    )


@callback(
    Output("date-picker", "date", allow_duplicate=True),
    Input("home", "n_clicks"),
    prevent_initial_call=True,
)
def current(nclick):
    return date.today()


@callback(
    Output("live-indicator", "children"),
    Input("date-picker", "date"),
)
def live_indicator(d):
    if not d:
        raise PreventUpdate
    d = date.fromisoformat(d)
    if d == date.today():
        indicator = ["Live  ", dbc.Badge(html.I(className="bi bi-dot"), color="danger")]
    else:
        indicator = [
            "Archive  ",
            dbc.Badge(html.I(className="bi bi-dot"), color="secondary"),
        ]
    return indicator


@callback(
    Output("date-picker", "date", allow_duplicate=True),
    Input("live-indicator", "n_clicks"),
    prevent_initial_call=True,
)
def live(nclicks):
    return date.today()


@callback(
    Output("date-picker", "date", allow_duplicate=True),
    Input("poll-interval", "n_intervals"),
    State("date-picker", "date"),
)
def poll_for_updates(n, d):
    if not d:
        raise PreventUpdate
    if date.today() != date.fromisoformat(d):
        raise PreventUpdate

    response = get(
        STATUS_LAYER,
        params={
            "where": "1=1",
            "outFields": "formatteddate",
            "orderByFields": "formatteddate desc",
            "f": "json",
            "returnGeometry": False,
            "resultRecordCount": 1,
        },
    )
    ts = response.json().get("features")[0].get("attributes").get("formatteddate")
    ts = datetime.fromtimestamp(ts / 1000).astimezone(timezone("America/Indianapolis"))
    if datetime.now(timezone("America/Indianapolis")) - ts < timedelta(
        minutes=2, seconds=30
    ):
        return d
    else:
        raise PreventUpdate


@callback(
    Output("last-poll", "children"),
    Input("poll-interval", "n_intervals"),
    Input("date-picker", "date"),
)
def poll_timestamp(n, d):
    return f"Last dashboard update: {datetime.now(timezone('America/Indianapolis')).strftime('%I:%M %p')}"


@callback(
    Output("incident-cards", "children", allow_duplicate=True), Trigger("today", "data")
)
def load_incidents():
    return incident_cards()


@callback(
    Output("incident-cards", "children", allow_duplicate=True),
    Trigger("poll-interval", "n_intervals"),
)
def update_incidents():
    starting_t = datetime.now(tz=timezone("America/Indianapolis")) - timedelta(
        minutes=2, seconds=1
    )
    response = get(
        OUTAGE_LAYER + "/query",
        params={
            "where": f"EditDate >= timestamp '{starting_t.strftime(r'%Y-%m-%d %H:%M:%S')}'",
            "outFields": "untitled_question_1,impacted_services,report_origin,resolution_time,resolution_method,resolution_notes,status,EditDate",
            "f": "json",
        },
    )

    response.raise_for_status()
    d_info = response.json()["features"]
    if len(d_info) == 0:
        raise PreventUpdate
    return incident_cards()

@callback(
    Output("date-picker", "date", allow_duplicate = True),
    Output("date-picker", "max_date_allowed"),
    Trigger("today", "data"),
    Input("override-date", "data")
)
def keep_date_up_to_date(override_date):
    if override_date:
        d = date.fromisoformat(override_date)
        return d, date.today()
    else:
        return date.today(), date.today()

@callback(
    Output("url", "href"),
    Input("date-picker", "date")
)
def update_url(d):
    if not d:
        raise PreventUpdate
    d = date.fromisoformat(d)
    if d == date.today():
        return "/status"
    return f"/status/?year={d.year}&month={d.month}&day={d.day}"