Erie Water Treatment IQSoft Home Assistant Integration 
=========================================================

Erie Connect IQSoft experimental integration for Home Assistant (mainly for my own use and experiments).
No support is given.

Integration works by polling Erie Connect API every 90 seconds. It uses API client from this repo:
https://github.com/tgebarowski/erie-connect

Installation
------------

1. Copy erie_watertreatment directory to custom_components/ directory of your Home Assistant configuration
2. In HomeAssistant choose Configuration | Integrations | Add (Orange + circle)
3. In opened dialog search for Erie Watertreatment IQ26
4. Provide login and password for Erie Connect 
5. Upon successful login new sensor will be exposed


Sensors exposed by this integration
-----------------------------------

All entities belong to one device named after your softener.

- sensor.erie_watertreatment_total_volume - Total volume since device installation (in liters). Water meter with long-term statistics.
- sensor.erie_watertreatment_nr_regenerations - Total number of regenerations, with long-term statistics
- sensor.erie_watertreatment_last_regeneration - Last regeneration timestamp
- sensor.erie_watertreatment_last_maintenance - Last maintenance timestamp
- sensor.erie_watertreatment_warnings - Active warnings, one per line
- sensor.erie_watertreatment_flow - Liters used since the previous poll. No statistics; use total volume for that.
- sensor.erie_watertreatment_flow_rate - Current flow, L/min
- sensor.erie_watertreatment_remaining_capacity - Liters the softener can treat before it regenerates
- sensor.erie_watertreatment_days_until_regeneration - Days until the next forced regeneration
- sensor.erie_watertreatment_water_hardness - Incoming water hardness as set on the softener (diagnostic)
- binary_sensor.erie_watertreatment_low_salt - `on` when any active warning mentions salt
- binary_sensor.erie_watertreatment_holiday_mode - `on` while holiday mode is active

The device page also shows the softener's serial number and firmware version.


Monthly and yearly statistics
-----------------------------

`total_volume` is a water meter (`device_class: water`, `state_class: total_increasing`),
so Home Assistant keeps its long-term statistics indefinitely. History starts on the day you install a version that includes this change.

- **Energy dashboard:** Settings → Dashboards → Energy → Water consumption → add
  `sensor.erie_watertreatment_total_volume`.
- **Statistics graph card** with monthly bars:

```yaml
type: statistics-graph
title: Water per month
entities:
  - sensor.erie_watertreatment_total_volume
stat_types:
  - change
chart_type: bar
period: month
days_to_show: 365
```

- **Utility meter** (month or year as a sensor):

```yaml
utility_meter:
  water_monthly:
    source: sensor.erie_watertreatment_total_volume
    cycle: monthly
  water_yearly:
    source: sensor.erie_watertreatment_total_volume
    cycle: yearly
```

### History imported from Erie Connect

Erie Connect keeps more history than Home Assistant has recorded. On start the integration imports it
as long-term statistics (and adds new hours every hour, two hours behind real time):

| Statistic | Contents |
|---|---|
| `erie_watertreatment:water_<device id>` | Water use in liters. Monthly totals for older years, hourly for about the last year. |
| `erie_watertreatment:salt_<device id>` | Salt used per regeneration, in kg, since the softener was connected |
| `erie_watertreatment:regenerations_<device id>` | Number of regenerations, since the softener was connected |

Use the water statistic as the Energy dashboard's water source to get years of history right away,
or show it in a `statistics-graph` card:

```yaml
type: statistics-graph
title: Water per month
entities:
  - erie_watertreatment:water_735   # your device id
stat_types:
  - change
chart_type: bar
period: month
days_to_show: 1825
```

Months before hourly data exists are stored as one value in the middle of the month, so they show
correctly in month and year views. The month with the meter reading from first connection is skipped.

### Upgrading from 1.0.x

- `binary_sensor.erie_watertreatment_low_salt` now reports `on`/`off` instead of `True`/`False`.
  Update automations that check `state: 'True'`.
- A `utility_meter` should use `total_volume` as its source, not `flow`.
- Home Assistant may warn that the unit of `sensor.erie_watertreatment_nr_regenerations` doesn't match its
  statistics. That happens when the first snapshot included states from the old sensor. Open
  Developer tools → Statistics, find Regenerations and choose **Fix issue**.


Exemplary template snippets
---------------------------

### water.yaml:

```yaml
- platform: template
  sensors:
    erie_watertreatment_last_maintenance_formatted_date:
      friendly_name: Last Maintenance Date
      value_template: >
        {% set timestamp = as_timestamp(states('sensor.erie_watertreatment_last_maintenance'), default=none) %}
        {{ timestamp | timestamp_custom("%d/%m/%Y @ %H:%M:%S", True) if timestamp is not none else 'unknown' }}

- platform: template
  sensors:
    erie_watertreatment_last_regeneration_formatted_date:
      friendly_name: Last Regeneration Date
      value_template: >
        {% set timestamp = as_timestamp(states('sensor.erie_watertreatment_last_regeneration'), default=none) %}
        {{ timestamp | timestamp_custom("%d/%m/%Y @ %H:%M:%S", True) if timestamp is not none else 'unknown' }}

- platform: template
  sensors:
    erie_watertreatment_time_until_maintenance:
      friendly_name: Time Until Maintenance
      value_template: >
        {% set maintenance = as_timestamp(states('sensor.erie_watertreatment_last_maintenance'), default=none) %}
        {% if maintenance is none %}
          unknown
        {% else %}
          {% set days = ((maintenance + 3600 * 24 * 30 * 12 - as_timestamp(now())) / (3600 * 24)) | round(0, "ceil") %}
          {% if days > 30 %}
            {{ (days / 30) | round(0, "ceil") }} months
          {% elif days > 14 %}
            {{ days }} days
          {% else %}
            {{ days }} days ❗️
          {% endif %}
        {% endif %}
```

Dashboard
---------

Built-in cards only. Replace `735` with your device id (Developer tools → Statistics, search "erie").

```yaml
type: vertical-stack
title: Water
cards:
  - type: horizontal-stack
    cards:
      - type: statistic
        name: Today
        entity: sensor.erie_watertreatment_total_volume
        stat_type: change
        period:
          calendar:
            period: day
      - type: statistic
        name: This month
        entity: erie_watertreatment:water_735
        stat_type: change
        period:
          calendar:
            period: month
      - type: statistic
        name: This year
        entity: erie_watertreatment:water_735
        stat_type: change
        period:
          calendar:
            period: year
  - type: entities
    entities:
      - type: conditional
        conditions:
          - entity: binary_sensor.erie_watertreatment_low_salt
            state: "on"
        row:
          entity: sensor.erie_watertreatment_warnings
          name: Warnings
      - entity: sensor.erie_watertreatment_flow_rate
      - entity: sensor.erie_watertreatment_remaining_capacity
      - entity: sensor.erie_watertreatment_days_until_regeneration
      - entity: sensor.erie_watertreatment_last_regeneration
        format: relative
      - entity: sensor.erie_watertreatment_last_maintenance
        format: date
      - entity: binary_sensor.erie_watertreatment_holiday_mode
  - type: statistics-graph
    title: Last 24 hours
    entities:
      - erie_watertreatment:water_735
    stat_types: [change]
    chart_type: bar
    period: hour
    days_to_show: 1
  - type: statistics-graph
    title: Last 30 days
    entities:
      - erie_watertreatment:water_735
    stat_types: [change]
    chart_type: bar
    period: day
    days_to_show: 30
  - type: statistics-graph
    title: Per month
    entities:
      - erie_watertreatment:water_735
    stat_types: [change]
    chart_type: bar
    period: month
    days_to_show: 730
  - type: statistics-graph
    title: Per year
    entities:
      - erie_watertreatment:water_735
    stat_types: [change]
    chart_type: bar
    period: year
    days_to_show: 1825
  - type: statistics-graph
    title: Salt per month
    entities:
      - erie_watertreatment:salt_735
    stat_types: [change]
    chart_type: bar
    period: month
    days_to_show: 365
```

"Today" uses the total volume sensor, which is current to the last poll. The graphs use the imported
history, which runs two hours behind but covers the whole period from the start.


Automations
-----------

### Notify when salt level is low (trigger at constant time)

```yaml
- alias: 'Low salt level in water softener'
  trigger:
    - platform: time
      at: '18:30:00'
  condition:
    - condition: state
      entity_id: binary_sensor.erie_watertreatment_low_salt
      state: 'on'
  action:
    - service: script.notify_my_iphone
      data:
        message: "🧂 Low salt level in water softener"

```

Development
-----------

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
```

Authors
-------

This Home Assistant integration was written by [Tomasz Gebarowski](gebarowski@gmail.com).
