from requests import get, post
import polars as pl
import polars_st as st
import toml
from pathlib import Path
from datetime import datetime, timedelta, date
from pytz import timezone
import io
from healthcheck import healthcheck
import os
import logging

# Set up logging for health check process
os.makedirs(Path(__file__).parent.parent.parent / "logs", exist_ok=True)
logging.basicConfig(
    filename=Path(__file__).parent.parent.parent / f"logs/{date.today()}_outages.log",
    encoding="utf-8",
    filemode="a",
    level=logging.INFO,
    format="[{levelname}] - {asctime} - {message}",
    style="{",
    datefmt=r"%Y-%m-%d %H:%M:%S",
)


def retrieve_config(path=Path(__file__).parent / "config.toml"):
    """Loads the configuration toml file. Used throughout checks to provide secrets and parameterize tests."""
    with open(path, "r") as f:
        config = toml.load(f)

    return config


def retrieve_healthcheck(starting_t, config):
    """Get recent data from healthcheck status layer and return as a polars dataframe"""
    response = get(
        config["outage"]["status_layer"] + "/query",
        params={
            "where": f"""{config['healthcheck']['status_layer_time_field']} >= timestamp '{starting_t.strftime(r"%Y-%m-%d %H:%M:%S")}'""",
            "outFields": "*",
            "f": "geojson",
        },
    )

    response.raise_for_status()

    content = io.StringIO(response.text)

    # polars_st provides geojson parsing here - easier than polars parsing json
    df = st.read_file(content)

    return df.lazy()


def stack_statuses(
    df: pl.LazyFrame | pl.DataFrame, field, time_field="t", end_time_field="end_t"
):
    """Helper function for pivoting several columns of healthchecks into a single column with the tested service as an attribute"""
    return df.select(
        service=pl.lit(field).alias("service"),
        status=field,
        t=time_field,
        end_t=end_time_field,
    )


def healthcheck_to_intervals(q: pl.LazyFrame, config, window):
    """"""
    services = pl.col(*config['outage']['monitored_services'])
    time_exp = pl.from_epoch(
        pl.col(config['healthcheck']['status_layer_time_field']), time_unit="ms"
    ).dt.convert_time_zone(config["healthcheck"]["timezone"])
    
    q = q.with_columns(
            t=time_exp,
            end_t=time_exp.shift(-1, fill_value=time_exp.max() + timedelta(minutes=5)),
        ).sort("t").with_columns(
            services.forward_fill().backward_fill()
    )

    uptime = pl.concat(
        [
            stack_statuses(q, service) for service in config['outage']['monitored_services']
        ],
        how="vertical",
    ).with_columns(
        #legacy system tracked up and down with 'OK' and 'Not Available'. This conversion accounts for that.
        pl.when(pl.col("status") == "OK").then(True).otherwise(False).alias("status"),
    )

    end_t = datetime.now(tz=timezone(config["healthcheck"]["timezone"]))
    start_t = end_t - timedelta(minutes=window * 2)
    df = (
        uptime.select(
            start_window=pl.datetime_range(
                start_t,
                end_t,
                timedelta(minutes=window),
                closed="left",
                time_zone=config["healthcheck"]["timezone"],
            ),
            end_window=pl.datetime_range(
                start_t,
                end_t,
                timedelta(minutes=window),
                closed="right",
                time_zone=config["healthcheck"]["timezone"],
            ),
        )
        .join_where(
            uptime,
            (pl.col("start_window") <= pl.col("end_t"))
            & (pl.col("end_window") >= pl.col("t")),
        )
        .group_by("service", "start_window", "end_window")
        .agg(
            #calculate uptime as 1 - downtime
            uptime=(
                1
                - (
                    (
                        ( # downtime window
                            pl.concat_list("end_window", "end_t").list.min()
                            - pl.concat_list("start_window", "t").list.max()
                        ).cast(pl.Int64)
                        * ~pl.col("status")
                    ).sum()
                    / (window * 60 * 1_000_000)
                )
            ),
            statuses=pl.col("status"),
        )
    )
    return df.sort("start_window", descending=True)


def detect_outage(concurrent_services=3, minutes_out=30):
    """Analyzes recent healthcheck data to report if an outage has been detected.
    A depth outage is an outage of a one or more services for an extended period of time.
    An width outage is an outage of multiple services for any amount of time.
    Reporting outages is meant to capture a more severe failure state than a single missed healthcheck that might heal on its own.
    
    Args:
        concurrent_services (int): number of services out at one time to trigger a width outage
        minutes_out (int): minutes one or more services are down to trigger a depth outage
        
    Returns:
        None: calls outage reporting or closing depending on healthcheck results."""
    
    logging.info("Checking outage")
    config = retrieve_config()

    #investigate the potential outage window by setting the start time
    sd = datetime.now(tz=timezone(config["healthcheck"]["timezone"])) - timedelta(
        minutes=minutes_out * 2
    )

    # get healthcheck data
    q = retrieve_healthcheck(sd, config)

    # Calculate uptimes for checking a depth outage
    uptime_depth = healthcheck_to_intervals(q, config, minutes_out)

    depth_outage = (
        uptime_depth.head(5).select((pl.col("uptime") <= 0.1).sum()).collect().item()
    ) > 0

    #report which outages have been out for as long as the window
    flagged_services = {}
    if depth_outage:
        flagged_services["d"] = (
            uptime_depth.head(5)
            .filter(pl.col("uptime") <= 0.1)
            .select("service")
            .collect()
            .to_series()
            .to_list()
        )

    # recompute same uptime info with an interval greater than the healthcheck interval
    uptime_width = healthcheck_to_intervals(q, config, config['healthcheck']['check_interval'] + 1)

    width_outage = (
        uptime_width.head(5).select((pl.col("uptime") < 1).sum()).collect().item()
        >= concurrent_services
    )

    #report which services are down
    if width_outage:
        flagged_services["w"] = (
            uptime_width.head(5)
            .filter(pl.col("uptime") < 1)
            .select("service")
            .collect()
            .to_series()
            .to_list()
        )

    logging.info(f"detected depth: {depth_outage}; detected width: {width_outage}")
    if depth_outage or width_outage:
        report_outage(flagged_services, config, concurrent_services, minutes_out)
    else:
        close_outages(config)


def get_active_outages(config):
    response = get(
        config["outage"]["outage_layer"] + "/query",
        params={
            "where": f"status != 'Resolved'",
            "outFields": "objectid, impacted_services, status",
            "f": "json",
        },
    )

    response.raise_for_status()
    d_info = response.json()
    df = pl.DataFrame(d_info["features"])
    if df.height == 0:
        return False

    df = df.select(pl.col("attributes").struct.unnest())
    return df


def report_outage(flagged_services, config, concurrent_services, minutes_out):
    """Open a new outage based on flagged services. Writes to a configured AGOL survey layer."""
    all_services = []
    depth = flagged_services.get("d")
    width = flagged_services.get("w")

    report_message = "Automated health check detected outage due to: \n"

    if depth:
        all_services += depth
        report_message += (
            f"Service(s) down for over {minutes_out} minutes: {', '.join(depth)} \n"
        )

    if width:
        all_services += width
        report_message += (
            f"{concurrent_services} or more services down: {', '.join(width)}"
        )

    all_services = set(all_services)
    logging.info(f"reporting outage for {all_services}")
    open_outages = get_active_outages(config)

    if open_outages is not False:
        impacts = (
            open_outages.select(pl.col("impacted_services").str.split(","))
            .to_series()
            .to_list()
        )
        if any([all_services == set(x) for x in impacts]):
            logging.info("not opening outage because one already exists")
            return

    import arcgis # delayed import to only if needed. Reduces startup time. Could replace with a lazy import when python version is updated to 3.15

    gis = healthcheck.authenticate_gis(**config["agol"])
    status_layer = arcgis.features.FeatureLayer(
        config["outage"]["outage_layer"], gis=gis
    )

    new_outage = [
        {
            "attributes": {
                # legacy fieldname that represents reported_time - don't judge :p
                "untitled_question_1": datetime.now(
                    tz=timezone(config["healthcheck"]["timezone"])
                ),
                "impacted_services": ",".join(list(all_services)),
                "report_origin": "Automated",
                "report": report_message,
                "status": "Submitted",
            }
        }
    ]
    a = status_layer.edit_features(adds=new_outage)
    logging.info("reported outage")
    if config['outage']['notifications_enabled']:
        post_outage_card(
            config["outage"]["teams_endpoint"], list(all_services), report_message
        )


def close_outages(config):
    """Closes open outages when all services are up again. Will close any active outage. Notes and resolution reason may require updating from analysts."""
    open_outages = get_active_outages(config)
    if open_outages is False:
        return

    outage_ids = open_outages.select("objectid").to_series().to_list()

    features = [
        {
            "attributes": {
                "ObjectId": i,
                "resolution_time": datetime.now(timezone("America/Indianapolis")),
                "resolution_method": "Auto-healed",
                "resolution_notes": "Services detected as healthy by automated health check",
                "status": "Resolved",
            }
        }
        for i in outage_ids
    ]
    import arcgis

    gis = healthcheck.authenticate_gis(**config["agol"])
    status_layer = arcgis.features.FeatureLayer(
        config["outage"]["outage_layer"], gis=gis
    )
    logging.info("Closing all outages")
    edits = status_layer.edit_features(updates=features)
    if config['outage']['notifications_enabled']:
        post_resolution_card(config["outage"]["teams_endpoint"])


def post_resolution_card(webhook_url):
    ""
    card = {
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": [
            {
                "type": "TextBlock",
                "text": "✅ Portal Health Problem Resolved",
                "weight": "Bolder",
                "size": "Large",
            },
            {
                "type": "TextBlock",
                "text": f"Reported: {datetime.now(timezone('America/Indianapolis'))}",
                "isSubtle": True,
            },
            {"type": "TextBlock", "text": "All services detected as up"},
        ],
    }

    payload = {
        "type": "message",
        "attachments": [
            {"contentType": "application/vnd.microsoft.card.adaptive", "content": card}
        ],
    }
    logging.info("posting resolution card")
    return post(webhook_url, json=payload)


def post_outage_card(webhook_url, services, message):
    all_services = ["accessdata", "healthcheck", "federation", "geocoder", "imagery"]
    service_status = {}

    for s in all_services:
        service_status[s] = not (s in services)

    status_rows = [
        {
            "type": "ColumnSet",
            "columns": [
                {
                    "type": "Column",
                    "width": 2,
                    "items": [{"type": "TextBlock", "text": name, "wrap": True}],
                },
                {
                    "type": "Column",
                    "width": 1,
                    "items": [
                        {"type": "TextBlock", "text": "✔️" if ok else "❌", "wrap": True}
                    ],
                },
            ],
        }
        for name, ok in service_status.items()
    ]

    card = {
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": [
            {
                "type": "TextBlock",
                "text": "‼️ Portal Health Problem Detected",
                "weight": "Bolder",
                "size": "Large",
            },
            {
                "type": "TextBlock",
                "text": f"Reported: {datetime.now(timezone('America/Indianapolis'))}",
                "isSubtle": True,
            },
            {"type": "TextBlock", "text": message},
            {"type": "Container", "items": status_rows},
        ],
    }

    payload = {
        "type": "message",
        "attachments": [
            {"contentType": "application/vnd.microsoft.card.adaptive", "content": card}
        ],
    }
    logging.info("posting outage card")
    return post(webhook_url, json=payload)


target = "https://default2199bfbaa4094f13b0c418b45933d88.d.environment.api.gov.powerplatform.microsoft.us:443/powerautomate/automations/direct/workflows/889135c582784fff97e0a3e971a9c82e/triggers/manual/paths/invoke?api-version=1&sp=%2Ftriggers%2Fmanual%2Frun&sv=1.0&sig=0xJ4S_U1Il4dTKOAaiEnuFi-mrdYb2shwC4CJutnYbI"
# r = post_health_adaptive_card(target, features)
# print(r)

if __name__ == "__main__":
    config = retrieve_config()
    services, minutes = config['outage']['concurrent_services_down'], config['outage']['single_service_down_minutes']
    detect_outage(services, minutes)