from arcgis.gis import GIS
import arcgis
import requests
import datetime
import time
import pytz
import functools
import logging
from urllib.parse import urlparse
from datetime import date
import toml
import os
from pathlib import Path

GET_TIMEOUT = 10
DELETE_TIMEOUT = 91


os.makedirs(Path(__file__).parent.parent.parent / "logs", exist_ok=True)
logging.basicConfig(
    filename=Path(__file__).parent.parent.parent
    / f"logs/{date.today()}_health_check.log",
    encoding="utf-8",
    filemode="a",
    level=logging.INFO,
    format="[{levelname}] - {asctime} - {message}",
    style="{",
    datefmt=r"%Y-%m-%d %H:%M:%S",
)


def timer(func):
    """Print the runtime of the decorated function"""

    @functools.wraps(func)
    def wrapper_timer(*args, **kwargs):
        start_time = time.perf_counter()
        value = func(*args, **kwargs)
        end_time = time.perf_counter()
        run_time = end_time - start_time
        logging.info(f"Finished {func.__name__}() in {run_time:.2f} secs")
        return value

    return wrapper_timer


def back_off(func, retries=3):
    """Decorator function for error handling and applying a back off/retry logic. All decorated health checks will be run multiple times up to the retry limit.
    Also logs error information when that occurrs. """

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        for i in range(retries):
            try:
                return func(*args, **kwargs)
            except Exception as e:
                logging.warning(f"[{func.__name__}]: Error: {e}", exc_info=False)
                logging.info(f"[{func.__name__}]: failed, retry {i + 1} / {retries}")
                if i + 1 == retries:
                    logging.warning(
                        f"[{func.__name__}]: Retries exhausted, health check on function failed"
                    )
                    break
                time.sleep(1.5 * (i + 1)) #escalating wait between retries
        return False # reports out a failed check if the check ends in error n times.

    return wrapper


@back_off
def authenticate_gis(url: str, username: str, password: str):
    return GIS(url, username, password, use_gen_token=True)


@back_off
def website_up(url: str):
    response = requests.get(url=url, timeout=GET_TIMEOUT)
    response.raise_for_status()
    return response.ok


@back_off
def test_feature_service_availability(itemid: str, query: str, gis: GIS):
    target_item = gis.content.get(itemid).layers[0]

    results = target_item.query(
        where=query, return_all_records=False, result_record_count=1, out_fields="name"
    )
    return bool(len(results))


def clear_healthcheck_workspace(folder_name, gis):
    """Clear old health check services before testing publish.
    Includes back up process to delete orphaned services by directly posting the delete endpoint."""
    base_url = urlparse(gis.url).netloc

    health_check_services_r = requests.get(
        f"https://{base_url}/server/admin/services/Hosted",
        params={"f": "pjson", "token": gis.session.auth.token()},
        timeout=GET_TIMEOUT * 3,
    )
    health_check_services_r.raise_for_status()

    # get list of services, filter to health check layers
    health_check_services = [
        y
        for y in [
            x.get("serviceName") for x in health_check_services_r.json().get("services")
        ]
        if "health_check_" in y
    ]

    results = []
    for service in health_check_services:
        logging.debug("Publishing: deleting " + service + " feature service")
        # delete system
        delete = requests.post(
            url=f"https://{base_url}/server/admin/services/Hosted/{service}.FeatureServer/delete?f=pjson&token={gis.session.auth.token()}",
            timeout=DELETE_TIMEOUT,
        )
        # arcgis server will send the result code in a response with 200 status code if there is an error on the server side, but the request works"
        delete.raise_for_status()
        results += [delete.text]
    logging.debug(str(results))
    folder = gis.content.folders.get(folder_name)
    if len(list(folder.list())):
        delete_all = [item.delete(force=True) for item in folder.list()]
    return True

def publish_from_web_source(poly_url, folder, item_properties, publish_properties):
    upload = folder.add(item_properties, data_url=poly_url)
 
    try:
        new_item = upload.result()
        published_service = new_item.publish(publish_parameters=publish_properties)
        if isinstance(published_service, arcgis.gis.Item):
            return published_service
        return False
    except Exception as e:
        logging.warning("publishing from online source failed: " + str(e))
        return False


def publish_from_local_source(path, folder: arcgis.gis._impl._content_manager.Folder, item_properties, publish_properties):
    upload = folder.add(item_properties, file = path)
    
    try:
        new_item = upload.result()
        published_service = new_item.publish(publish_parameters=publish_properties)
        if isinstance(published_service, arcgis.gis.Item):
            return published_service
        return False
    except Exception as e:
        logging.warning("publishing from online source failed: " + str(e))
        return False

@back_off
def test_publishing(poly_url: str, local_fallback: str, folder_name: str, service_name: str, gis: arcgis.GIS):

    try:
        clear = clear_healthcheck_workspace(folder_name, gis)

    except Exception as e:
        logging.warning("clearing old feature classes failed critically: " + str(e))

    folder = gis.content.folders.get(folder_name)

    base_url = urlparse(gis.url).netloc
    health_check_services_r = requests.get(
        f"https://{base_url}/server/admin/services/Hosted",
        params={"f": "pjson", "token": gis.session.auth.token()},
        timeout=GET_TIMEOUT * 3,
    )
    health_check_services_r.raise_for_status()

    # get list of services, filter to health check layers
    health_check_services = [
        y
        for y in [
            x.get("serviceName") for x in health_check_services_r.json().get("services")
        ]
        if "health_check_" in y
    ]

    exist_items = [x.title for x in list(folder.list())] + health_check_services
    item_index = 1
    d = datetime.datetime.now()
    item_name = f"health_check_{d.month}_{d.day}_{d.hour}_{str((item_index)).zfill(2)}"
    

    while item_name in exist_items:
        item_index += 1
        item_name = f"health_check_{d.month}_{d.day}_{d.hour}_{str((item_index)).zfill(2)}"

    item_properties = {
        "title": item_name,
        "description": "polygon to test if Portal is accepting publishing requests",
        "tags": "status",
        "type": "Shapefile",
    }
    publish_properties = {
        "name": item_name,
        "description": "service to test that portal publishing is up",
    }
    print(exist_items)
    print(item_name)

    published_service = publish_from_web_source(poly_url, folder, item_properties, publish_properties)        
    if not published_service:
        published_service = publish_from_local_source(local_fallback, folder, item_properties, publish_properties)
    
    return isinstance(published_service, arcgis.gis.Item)


@back_off
def test_federation(gis):
    federation_status = gis.admin.federation.validate_all()
    success = federation_status.get("status") == "success"
    if not success:
        raise Exception(str(federation_status))
    return success


@back_off
def test_portal_healthcheck(gis):
    base_url = f"{gis.url}/portaladmin/healthCheck?f=pjson"
    response = requests.get(url=base_url, timeout=GET_TIMEOUT)
    response.raise_for_status()

    r = response.json()
    success = r.get("status") == "success"
    if not success:
        raise Exception(str(r.get("status")))
    return success


@back_off
def test_geocoder(url_string, reference_response):

    check = requests.get(url=url_string, timeout=GET_TIMEOUT)

    check.raise_for_status()
    if check.json() == reference_response:
        return True
    else:
        raise Exception(str(check.json()))


@back_off
def test_imagery(url):
    check = requests.get(url=url, timeout=GET_TIMEOUT)
    check.raise_for_status()
    info = check.json()
    if "NoData" in info.get("value"):
        raise Exception("Imagery appears to be down")
    return True


@back_off
def write_status(target, features, gis):
    status_layer = gis.content.get(target).layers[0]
    edit_result = status_layer.edit_features(adds=[features])
    if not edit_result.get("addResults"):
        logging.critical("failed to write health check result")
        raise Exception
    return edit_result


@timer
def health_check(config_path, services="all", override_target=None):

    all_services = [
        "accessdata",
        "publishing",
        "healthcheck",
        "federation",
        "geocoder",
        "imagery",
    ]
    if services == "all":
        services = all_services

    if override_target is not None:
        if override_target == "prod":
            target = "a0dc3dd27f4646b1b1a1f55688f29496"
        elif override_target == "dev":
            target = "0dbfca4060d5412db10b830b84d78b4e"
        else:
            target = None
    else:
        target = None
    with open(config_path, "r") as f:
        config = toml.load(f)

    healthcheck = config.get("healthcheck")
    if target:
        healthcheck["status_layer"] = target
    timezone = healthcheck["timezone"]
    global GET_TIMEOUT
    GET_TIMEOUT = healthcheck["get_timeout"]

    global DELETE_TIMEOUT
    DELETE_TIMEOUT = healthcheck["delete_timeout"]

    try:
        # default tested services to false, untested services to null
        attributes = {}

        #Imagery is on a different service: check it first and don't override the result if there are 504s on gisdata
        if "imagery" in services:
            imagery = test_imagery(config["imagery"]["url"])
            attributes["imagery"] = "OK" if imagery else "Not Available"


        portal_up = website_up(healthcheck.get("portal_site")) and website_up(
            healthcheck.get("server_site")
        )

        agol = config.get("agol")
        agol_gis = authenticate_gis(
            agol.get("url"), agol.get("username"), agol.get("password")
        )

        if agol_gis == False:
            logging.critical("Can't connect to AGOL")
            raise Exception

        if not portal_up:
            now_est = datetime.datetime.now(pytz.timezone(healthcheck.get("timezone")))
            features = {
                "attributes": {
                    "accessdata": "Not Available",
                    "publishing": "Not Available",
                    "federation": "Not Available",
                    "healthcheck": "Not Available",
                    "geocoder": "Not Available",
                    "lastupdate": now_est.strftime("%m-%d-%Y, %I:%M:%S %p"),
                    "formatteddate": now_est,
                },
                "geometry": {"x": -118.15, "y": 33.80},
            }
            #if imagery was checked, add its result to the healthcheck. Otherwise leave blank because a gisdata outage does not directly impact imagery
            if 'imagery' in attributes.keys():
                features['attributes'] |= attributes 

            return write_status(healthcheck.get("status_layer"), features, agol_gis)

        portal = config.get("portal")

        p_gis = authenticate_gis(
            portal.get("url"), portal.get("username"), portal.get("password")
        )
        if "accessdata" in services:
            query = config.get("query")
            access_data = test_feature_service_availability(
                query.get("item_id"), query.get("query"), p_gis
            )
            attributes["accessdata"] = "OK" if access_data else "Not Available"

        if "federation" in services:
            federation = test_federation(p_gis)
            attributes["federation"] = "OK" if federation else "Not Available"

        if "healthcheck" in services:
            healthcheck_result = test_portal_healthcheck(p_gis)
            attributes["healthcheck"] = "OK" if healthcheck_result else "Not Available"

        if "geocoder" in services:
            gc_url = config["geocoder"]["url"]["url_string"]
            reference_response = config["geocoder"]
            del reference_response["url"]
            geocoder = test_geocoder(gc_url, reference_response)
            attributes["geocoder"] = "OK" if geocoder else "Not Available"

        if "publishing" in services:
            publishing = config.get("publishing")
            publishing = test_publishing(**publishing, gis=p_gis)
            attributes["publishing"] = "OK" if publishing else "Not Available"

    except KeyboardInterrupt:
        print("test timed out")
        logging.critical("test timed out")

    finally:
        now_est = datetime.datetime.now(pytz.timezone(timezone))

        features = {
            "attributes": attributes
            | {
                "lastupdate": now_est.strftime("%m-%d-%Y, %I:%M:%S %p"),
                "formatteddate": now_est,
            },
            "geometry": {"x": -118.15, "y": 33.80},
        }

    return write_status(healthcheck["status_layer"], features, agol_gis), features


if __name__ == "__main__":
    cfg = r'C:\Users\TimClark\Documents\code\portal-health\healthcheck\src\healthcheck\config.toml'
    add_result, features = health_check(cfg, 'publishing')

    add_result
