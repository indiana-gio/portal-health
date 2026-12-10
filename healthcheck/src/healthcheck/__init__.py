from . import healthcheck
import argparse
from pathlib import Path
from . import detect_outage

__all__ = ["healthcheck", "detect_outage"]


def main():
    parser = argparse.ArgumentParser(
        prog="status",
        description="Execute a health check on the listed portal services",
    )
    subparsers = parser.add_subparsers()
    outage = subparsers.add_parser(
        "detect-outage",
    )
    check = subparsers.add_parser(
        "check",
    )
    check.add_argument(
        "services",
        action="store",
        nargs="*",
        help="""List of services to health check, from the list of:
[accessdata, publishing, federation, healthcheck, geocoder, imagery]
or "all" to do the full list.""",
    )
    check.add_argument(
        "-t",
        "--target",
        nargs=1,
        required=False,
        help="target status layer, either dev, prod, or a specific portal id",
    )
    check.add_argument(
        "-c",
        "--config",
        action="store",
        nargs=1,
        required=False,
        help="specifify an alternative configuration toml file. Use the packaged version as a template.",
    )
    check.set_defaults(func=call_healthcheck)

    outage.add_argument(
        "-p", action="store_false", help="include publishing", required=False
    )
    outage.add_argument("--concurrent-services", "-s", action="store_const", default=3)
    outage.add_argument("--outage-time", "-t", action="store_const", default=30)
    outage.set_defaults(func=call_detect_outage)

    args = parser.parse_args()
    args.func(args)


def call_healthcheck(args):

    assert (
        all(
            [
                x
                in [
                    "accessdata",
                    "publishing",
                    "healthcheck",
                    "federation",
                    "geocoder",
                    "imagery",
                ]
                for x in args.services
            ]
        )
        or args.services[0] == "all"
    ), """argument must either specify services in the list \
        ['accessdata', \
        'publishing', \
        'healthcheck', \
        'federation', \
        'geocoder', \
        'imagery'] \
        or 'all'""".replace("        ", "")

    target_override = args.target

    config = args.config if args.config else Path(__file__).parent / "config.toml"

    services = args.services[0] if args.services == ["all"] else args.services

    healthcheck.health_check(
        config_path=config, override_target=target_override, services=services
    )


def call_detect_outage(args):
    print("checking for outages...")
    concurrent = args.concurrent_services
    mins = args.outage_time
    detect_outage.detect_outage(concurrent, mins)
