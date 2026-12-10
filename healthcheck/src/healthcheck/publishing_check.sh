#!/bin/bash

cd /home/ubuntu/portal-health/healthcheck
/home/ubuntu/.local/bin/uv run healthcheck check publishing
echo "healthcheck complete"