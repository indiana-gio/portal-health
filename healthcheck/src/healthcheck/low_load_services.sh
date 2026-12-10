#!/bin/bash
#install uv with default settings or replace with your path
cd /home/ubuntu/portal-health/healthcheck 
/home/ubuntu/.local/bin/uv run healthcheck check accessdata healthcheck federation geocoder imagery
/home/ubuntu/.local/bin/uv run healthcheck detect-outage
echo "healthcheck complete"