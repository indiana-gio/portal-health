# portal-health
A health check system and dashboard for publicly distributing uptime information about ArcGIS Enterprise deployments. 

<img width="1901" height="863" alt="screenshot of a dashboard showing server uptime for the IGIO." src="https://github.com/user-attachments/assets/91117e61-229e-40c7-921d-6037ca25157f" />

This is the public version of the system behind [https://gismonitor.gio.in.gov/status/](https://gismonitor.gio.in.gov/status/).

## Health check system

`healthcheck/` contains a submodule that runs health checks. This section requires the most configuration. The Indiana Geographic Information Office (IGIO) has both an ArcGIS Enterprise site and ArcGIS Online instance. We use ArcGIS Online as the backend database for storing health check information and serving it to the dashboard. If your organization only has ArcGIS Enterprise, there is an obvious problem that the data would be stored on the same system being measured. To deploy this system without ArcGIS Online, the project should be forked and a different backend (sqlite, postgres, etc) should be supported. The IGIO is not currently planning on developing that functionality in this project.

### Status Layer

An ArcGIS Feature layer for storing server statuses. Review the feature layer [here](https://services2.arcgis.com/DXfJ1UFKElRbbqT4/arcgis/rest/services/Portal_Status_Layer/FeatureServer) to see the layer schema. The key fields include one column for each enterprise function being monitored, and a timestamp field. 

### Outage Layer

An ArcGIS Survey123 layer that is extended to manage outage incidents. This layer powers the RSS feed and the incident cards. View the feature layer and schema [here](https://services2.arcgis.com/DXfJ1UFKElRbbqT4/arcgis/rest/services/survey123_eac7fdd47a5b45388afbb7f5ed154e47/FeatureServer).

### Configuration

To run a healthcheck system, system administrators will need to choose the appropriate data layers to set up for testing. Most of the tests are configured in `healthcheck/src/healthcheck/config.toml`. the file `config.toml.template` explains each test is configured.

### Status Dashboard

The status dashboard should run on any computer without changes because it points at the IGIO's publicly available endpoints. To set it up for other purposes, set different target feature layers in `src/settings.py` and make the appropriate edits to the website layout (ie changing the name and description to describe your deployment rather than the IGIO's). 

Run the development server with `uv run portal-health -d` and the production server by ommitting `-d`.

## Feedback
Reach out to [Tim Clark](mailto:timclark@iot.in.gov) or send an email to the [IGIO](mailto:gissupport@iot.in.gov) with comments and questions.
