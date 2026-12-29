# Energy Tracker Import for Home Assistant

Imports your meters from [Energy Tracker](https://www.energy-tracker.app) into Home Assistant's long-term statistics, so they can be used in the Energy dashboard. It only reads from Energy Tracker.

## Why this exists

The [official integration](https://github.com/energy-tracker/home-assistant-energy-tracker) sends readings from Home Assistant to Energy Tracker, but does not read anything back. This was [requested](https://github.com/energy-tracker/home-assistant-energy-tracker/issues/2), and the developers plan to support more of their API later. This project fills the gap until then. Once the official integration can do the same, please use that one.

- **Independent:** it is not affiliated with or supported by Energy Tracker. It uses their public API and their official Python client. Please report problems [here](https://github.com/szhajdu/ha-energy-tracker-import/issues), not to them.
- **AI-generated:** all code, tests and documentation were written by AI (Claude) under human direction. Automated tests cover the code, and it was tried with a real Energy Tracker account. Use it at your own risk.

<!-- ha-marketplace:exclude-start -->
## Install

Needs Home Assistant 2026.10 or newer.

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=szhajdu&repository=ha-energy-tracker-import&category=integration)

Click the button and download the integration. Without the Marketplace, copy the folder `custom_components/energy_tracker_import` into the `custom_components` folder of your configuration and restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Set up

1. In Energy Tracker, open **API > Access Tokens** and create a token with the permissions `read:measuring-device` and `read:daily-values`.
2. In Home Assistant, open **Settings > Devices & services > Add integration**, choose **Energy Tracker Import** and paste the token.
3. Choose **Add meter** for each meter you want to import. Select its type and unit. Factor and prices are optional.
4. Open **Settings > Dashboards > Energy** and add the meter there. If you entered prices, choose **Use an entity tracking the total costs** and select the statistic that ends in "cost".

## Good to know

- The first import covers all readings. After that, data is updated once a day and whenever you press **Sync now**.
- Energy Tracker spreads usage evenly between two readings. The more often you read a meter, the better the charts. Each day is stored as one value.
- The statistics are called `energy_tracker_import:gas_usage` and `energy_tracker_import:gas_cost`, after the name of the meter when you add it. Renaming the meter later does not change them.
- Corrected or deleted readings are taken over with the next import.
- Without a factor, gas can be imported in m³. To get kWh, use the factor from your bill, for example 11.
- Costs contain the price per unit only, not the base fee. Days before the first price cost 0.
- Virtual meters are not supported.
- If something does not work, choose **Download diagnostics** in the menu of the integration and attach the file to your issue. It does not contain your token.
- Removing a meter or the integration keeps the imported data. Delete it under **Developer tools > Statistics** if you do not need it.

## Development

You only need Docker and `make`, all tools run in containers.

| Command | What it does |
|---|---|
| `make check` | All checks. GitHub also validates the repository for the Marketplace |
| `make lint` | Style and formatting with Ruff |
| `make types` | Types with mypy in strict mode |
| `make test` | Tests with pytest, `make test ARGS="-k token"` for some of them |
| `make hassfest` | Home Assistant's own checks for integrations |
| `make format` | Fixes style and formatting |
| `make update` | Updates the locked dependencies |
| `make up` | Starts a Home Assistant at http://localhost:8124 to try the integration, `make down` stops it |

Dependencies are managed by [uv](https://docs.astral.sh/uv/). With uv installed, everything also works without Docker, for example `uv run pytest`. To check each commit, run `uv run pre-commit install` once.

`series.py` contains the calculation and does not depend on Home Assistant. `importer.py` writes to the statistics, `coordinator.py` connects both with the Energy Tracker API.

To publish a version, change it in `manifest.json` and `pyproject.toml`, then create a GitHub release with the tag `v` and the version.

## License

[MIT](LICENSE)
