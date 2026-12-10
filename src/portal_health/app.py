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
from datetime import date, datetime, timedelta
import requests
import polars as pl
import dash_bootstrap_components as dbc
import polars as pl
from waitress import serve
from feedgen.feed import FeedGenerator
from feedgen.ext.base import BaseExtension, BaseEntryExtension
from feedgen.util import xml_elem, formatRFC2822
from flask import Flask, Response, url_for
from portal_health.figures import (
    get_incidents,
)
from pytz import timezone
from portal_health.settings import *

"""
=====================================================================
                            Configuration
=====================================================================
"""
flask_app = Flask(__name__)

app = DashProxy(
    __name__,
    server = flask_app,
    title="IGIO Enterprise Status",
    transforms=[ServersideOutputTransform(), TriggerTransform()],
    external_stylesheets=[dbc.themes.ZEPHYR, dbc.icons.BOOTSTRAP],
    requests_pathname_prefix = "/status/",
    routes_pathname_prefix = "/status/",
    health_endpoint="healthcheck",
    use_pages = True,
    meta_tags=[
        {"name": "viewport", "content": "width=device-width, initial-scale=1"},
    ],
)

app.layout = [
    dash.page_container
]

"""
=====================================================================
                            RSS
=====================================================================
"""

def get_incidents():
    starting_t = date.today() - timedelta(days=INCIDENT_DAYS)
    response = requests.get(
        OUTAGE_LAYER + "/query",
        params={
            "where": f"untitled_question_1 >= timestamp '{starting_t.strftime(r'%Y-%m-%d %H:%M:%S')}' AND visible = 1",
            "outFields": "objectid,untitled_question_1,impacted_services,report_origin,resolution_time,resolution_method,resolution_notes,status,EditDate,CreationDate",
            "f": "json",
        },
    )

    response.raise_for_status()
    d_info = response.json()
    features = d_info.get("features")
    return features

class UpdatedOnEntryExt(BaseEntryExtension):
    def __init__(self):
        self.__rss_updatedOn = None 

    def extend_rss(self, entry):
        if self.__rss_updatedOn:
            updated_on = xml_elem('updatedOn', entry)
            updated_on.text = formatRFC2822(self.__rss_updatedOn)
        return entry

    def updated_on(self, updated_on = None):
        """date that the entry was signifigantly modified on"""
        if updated_on is not None:
            self.__rss_updatedOn = updated_on
        return self.__rss_updatedOn

class UpdatedOnExt(BaseExtension):
    def extend_rss(self, feed):
        return feed

@flask_app.route("/status/incidents.rss")
def rss_feed():
    posts = get_incidents()

    df = pl.DataFrame(posts)
    time_cols = pl.col('untitled_question_1', "resolution_time", "EditDate")
    
    df = (df.select(pl.col("attributes").struct.unnest())
        .with_columns(
            pl.from_epoch(time_cols, "ms").dt.convert_time_zone("America/Indianapolis")
        )
        .sort("untitled_question_1", descending=True)
    ).rename({'untitled_question_1': 'reported_time'})

    df_dict = df.to_dict()

    fg = FeedGenerator()
    fg.register_extension('upd', UpdatedOnExt, UpdatedOnEntryExt, rss = True)
    fg.title('IGIO Enterprise Support Incidents')
    fg.subtitle("Tracking feed for publishing updates about IGIO ArcGIS Enterprise server incidents")
    fg.link(href=url_for('/status/', _external=True), rel='alternate')
    #fg.link(href = url_for('index', _external = True), rel = 'alternate')
    fg.description('RSS Feed for keeping track of IGIO Enterprise incidents for https://gisdata.in.gov. Incidents are created by ' \
    'user reports or through automated detection. When the automated health check detects that three or more services ' \
    'have failed or at least one service has failed for 30 minutes, an incident is created. Incidents progress through ' \
    'stages. When the IGIO is working on a fix, the status progresses to \'Investigating\'. When a fix is being ' \
    'implemented, the status progresses to \'Performing fix\'. When functionality is restored, the incident is ' \
    'marked as resolved.')
    fg.ttl(3)
    fg.language('en')
    fg.logo("https://www.in.gov/dA/89bd0bb5bb/IGIO-Gray-Logo-for-Website.png")
    fg.author({"name": "Indiana Geographic Information Office", "email": "gissupport@iot.in.gov"})

    for i in range(df.height):
        try:
            p = {col: df_dict[col][i] for col in df.columns}
            p['reported_time'] = p['reported_time'].astimezone(tz=timezone("America/Indianapolis"))
            p['EditDate'] = p['EditDate'].astimezone(tz=timezone("America/Indianapolis"))
            p['resolution_time'] = p['resolution_time'].astimezone(tz=timezone("America/Indianapolis")) if p['resolution_time'] else None

            duration = (
                    p['resolution_time'] - p['reported_time']
                    if p['resolution_time']
                    else datetime.now(tz = timezone('America/Indianapolis')) - p['reported_time']
                )
            if duration.total_seconds() >= 3600:
                duration_note = f"{int(duration.total_seconds() // 3600)}h {int(duration.total_seconds() % 3600 // 60)}m"
            else:
                duration_note = f"{int(duration.total_seconds() % 3600 // 60)}m"

            fe = fg.add_entry(order = 'append')
            fe.id(str(p['objectid']))
            fe.title(f'Open Incident #{p['objectid']} -  {p['reported_time'].strftime(r"%a %b %e")}' if p['status'] != 'Resolved' else f'Resolved Incident #{p['objectid']} - {p['reported_time'].strftime(r"%a %b %e")}')
            fe.link(href=f"https://gismonitor.gio.in.gov/status/?year={p['reported_time'].year}&month={p['reported_time'].month}&day={p['reported_time'].day}", 
                hreflang = 'en',
                rel = 'alternate')
            fe.description(f"Impacted Services: {p['impacted_services'].replace(',', ', ')}. Duration: {duration_note}")
            fe.content("\n".join(
                [f"Impacted Services: {p['impacted_services'].replace(',',', ')}",
                f"Status: {p['status']}",
                f"Reported: {p['reported_time'].strftime(r"%m/%d, %H:%M")}",
                f"Resolution time: {p['resolution_time'].strftime(r"%m/%d, %H:%M") if p['resolution_time'] else "N/A"}",
                f"Last update: {p['EditDate'].strftime(r"%m/%d, %H:%M") if p['EditDate'] else "N/A"}",
                f"Report source: {p['report_origin'] if p['report_origin'] else "N/A"}",
                f"Resolution reason: {p['resolution_method']}",
                f"Resolution notes: {p['resolution_notes']}",
                ]))
            fe.pubDate(p['EditDate'])
            fe.author({"name": "Indiana Geographic Information Office", "email": "gissupport@iot.in.gov"})
            #fe.upd.updated_on(p['EditDate'])
            if p['status'] != 'Resolved':
                fe.ttl(1)
            else:
                fe.ttl(60 * 24)
        except:
            continue

    return Response(fg.rss_str(pretty = True), mimetype='application/rss+xml')

"""
=====================================================================
                        Serve app
=====================================================================
"""

def serve_app(debug):
    if debug:
        app.run(debug=True)
    else:
        print(f"serving application at http://localhost:{PRODUCTION_PORT}/status/")
        serve(app.server, listen=f"*:{PRODUCTION_PORT}", threads=8)


if __name__ == "__main__":
    debug = True
    serve_app(debug)
