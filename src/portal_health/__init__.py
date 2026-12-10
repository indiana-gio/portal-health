from portal_health.app import serve_app
import argparse


def main():
    parser = argparse.ArgumentParser(
        prog="PortalHealthDashboard",
        description="Run a dashboard for monitoring the health of https://gisdata.in.gov, IGIO geocoding, and dedicated imagery services",
    )
    parser.add_argument(
        "-d",
        "--debug",
        action="store_true",
        help="run with flask's built in development server. Default is a production waitress server.",
    )

    args = parser.parse_args()
    if args.debug:
        debug = True
    else:
        debug = False

    return serve_app(debug)


if __name__ == "__main__":
    main()
