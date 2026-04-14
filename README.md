# Inverclyde Bin Collections — Home Assistant Custom Integration

A Home Assistant custom integration that reads your bin collection schedule directly from the Inverclyde Council noticeboard map service.

## Features

- **Two sensors** per postcode:
  - **Next Bin Collection** — date and bin type(s) for the upcoming collection
  - **Following Bin Collection** — date and bin type(s) for the week after
- Each sensor exposes attributes:
  - `bin_types` — e.g. `Blue Bin` or `Black Bin & Food Bin`
  - `description` — the full human-readable text shown on the council website
  - `uplift_day` — your regular collection day (e.g. `Monday`)
  - `postcode` — the postcode this data is for
- Data refreshes every **12 hours**
- Configured entirely through the Home Assistant UI (no YAML required)

## Installation

### HACS (recommended)

> If you use HACS, add this repository as a custom repository and install from there.

### Manual

1. Copy the `custom_components/inverclyde_bins` folder into your Home Assistant `config/custom_components/` directory.
   ```
   config/
   └── custom_components/
       └── inverclyde_bins/
           ├── __init__.py
           ├── config_flow.py
           ├── const.py
           ├── coordinator.py
           ├── manifest.json
           ├── sensor.py
           ├── strings.json
           └── translations/
               └── en.json
   ```
2. Restart Home Assistant.
3. Go to **Settings → Devices & Services → Add Integration** and search for **Inverclyde Bin Collections**.
4. Enter your postcode (e.g. `PA13 4PN`) and click **Submit**.

## Example Lovelace card

```yaml
type: entities
title: Bin Collections
entities:
  - entity: sensor.inverclyde_bins_next_bin_collection_pa134pn
    name: Next collection
  - entity: sensor.inverclyde_bins_following_bin_collection_pa134pn
    name: Following collection
```

Or with a Markdown card showing full details:

```yaml
type: markdown
title: Bin Collections
content: >
  **Next:** {{ states('sensor.inverclyde_bins_next_bin_collection_pa134pn') }}
  ({{ state_attr('sensor.inverclyde_bins_next_bin_collection_pa134pn', 'bin_types') }})

  **Following:** {{ states('sensor.inverclyde_bins_following_bin_collection_pa134pn') }}
  ({{ state_attr('sensor.inverclyde_bins_following_bin_collection_pa134pn', 'bin_types') }})

  *Your regular collection day is
  {{ state_attr('sensor.inverclyde_bins_next_bin_collection_pa134pn', 'uplift_day') }}.*
```

## Example automation — reminder the evening before

```yaml
alias: Bin collection reminder
trigger:
  - platform: template
    value_template: >
      {% set next = states('sensor.inverclyde_bins_next_bin_collection_pa134pn') %}
      {% if next not in ('unknown', 'unavailable') %}
        {% set collection_date = strptime(next, '%A %dth %B %Y') %}
        {{ (collection_date - now()).days == 1 and now().hour == 18 }}
      {% else %}
        false
      {% endif %}
action:
  - service: notify.notify
    data:
      title: "🗑️ Bin reminder"
      message: >
        Put the {{ state_attr('sensor.inverclyde_bins_next_bin_collection_pa134pn', 'bin_types') }}
        out tonight — collection is tomorrow
        ({{ states('sensor.inverclyde_bins_next_bin_collection_pa134pn') }}).
```

## Notes

- This integration scrapes the public Inverclyde Council noticeboard map at `maps.inverclyde.gov.uk`. It uses the same API calls the website makes in your browser — no login or API key is required.
- The postcode must be within the Inverclyde council area (PA14–PA16, PA13 etc.).
- If the council changes their website, the integration may need updating.
