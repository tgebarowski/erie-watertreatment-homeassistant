Erie Water Treatment for Home Assistant
=======================================

A custom integration for Erie IQSoft water softeners (IQ26 and others that use the
**Erie Connect** app). It reads your softener from the Erie Connect cloud and gives you
water use, salt use and softener status in Home Assistant, including **years of history**
imported from Erie Connect.

Experimental and made for my own use; no support is given. It uses the
[erie-connect](https://github.com/tgebarowski/erie-connect) API client.

![Water per month](img/chart-per-month.png)

What you get
------------

- **Water use per hour, day, month and year**, with history imported from Erie Connect: monthly
  totals back to the first connection and hourly values for about the last year.
- **Salt used and regenerations**, per regeneration, since the softener was connected.
- **Live status:** flow rate, capacity left until the next regeneration, days until a forced
  regeneration, low salt, holiday mode and active warnings.
- **Energy dashboard support:** use the imported water statistic as a water source.
- **One device** with all entities, the softener's serial number and firmware version.

Requirements
------------

- Home Assistant 2026.x (tested with 2026.10) with the `recorder` integration (on by default).
- An Erie Connect account with your softener registered in the Erie Connect app.

Installation
------------

1. Copy the `erie_watertreatment` folder into `custom_components/` in your Home Assistant
   configuration folder.
2. Restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration** and search for **Erie Water Treatment IQ26**.
4. Sign in with your Erie Connect email and password. The first active softener on the account is used.

On the first start the integration imports your history from Erie Connect in the background. That
takes 2–3 minutes; see [History](#history-from-erie-connect).

Entities
--------

All entities belong to one device named after your softener. The integration polls Erie Connect every
2 minutes.

<img src="img/device-page.png" alt="Device page with all Erie entities" width="380">

| Entity | What it shows | Unit | Long-term statistics |
|---|---|---|---|
| `sensor.erie_watertreatment_total_volume` | Water treated since installation (a water meter) | L | yes |
| `sensor.erie_watertreatment_nr_regenerations` | Regenerations since installation | – | yes |
| `sensor.erie_watertreatment_flow_rate` | Current flow | L/min | yes |
| `sensor.erie_watertreatment_remaining_capacity` | Water the softener can treat before it regenerates | L | yes |
| `sensor.erie_watertreatment_days_until_regeneration` | Days until the next forced regeneration | d | – |
| `sensor.erie_watertreatment_last_regeneration` | When the last regeneration ran | timestamp | – |
| `sensor.erie_watertreatment_last_maintenance` | When the softener was last serviced | timestamp | – |
| `sensor.erie_watertreatment_warnings` | Active warnings, one per line; `unknown` when there are none | – | – |
| `sensor.erie_watertreatment_water_hardness` | Incoming water hardness set on the softener (diagnostic) | °dH, °fH or ppm | – |
| `sensor.erie_watertreatment_flow` | Usage since the last poll. Kept for older dashboards; use total volume instead. | L | – |
| `binary_sensor.erie_watertreatment_low_salt` | `on` when a warning mentions salt | – | – |
| `binary_sensor.erie_watertreatment_holiday_mode` | `on` while holiday mode is active | – | – |

History from Erie Connect
-------------------------

Home Assistant only records statistics from the day an entity exists. Erie Connect has kept your
history all along, so the integration imports it as three statistics:

| Statistic ID | Contents | Unit |
|---|---|---|
| `erie_watertreatment:water_<id>` | Water use | L |
| `erie_watertreatment:salt_<id>` | Salt used by regenerations | kg |
| `erie_watertreatment:regenerations_<id>` | Number of regenerations | – |

`<id>` is your softener's Erie Connect device id. To find it, open **Developer tools → Statistics**
and search for "erie".

**How the import works:**

- **First start:** the integration imports everything Erie Connect has:
  - Water use: monthly totals for older months (Erie Connect keeps only those), then hourly values
    from the month where daily detail starts (about the last 13 months).
  - Every regeneration with its salt.
- **After that, every hour:** it adds the hours that have ended. It stays **two hours behind real time**
  so the cloud has complete data for each hour.
- **Restarts are safe:** if Home Assistant restarts during the first import, the import starts over.
  After that, each run continues from the last imported hour.

Each older month is stored as one value in the middle of that month, so month and year views are
correct; day views for those months show the whole month on one day. The month that holds the meter
reading from the softener's first connection (far larger than any real month) is skipped.

### Energy dashboard

Go to **Settings → Dashboards → Energy → Water consumption → Add water source** and choose
**`<softener name>` water** (`erie_watertreatment:water_<id>`). That shows all imported history. If you
add the total volume sensor instead, you get data only from the day you installed this version,
without the 2-hour delay.

### Monthly and yearly sensors

Statistics cover charts and the Energy dashboard. If you also want this month's or this year's use
as a sensor, for automations for example, add a utility meter on the total volume sensor:

```yaml
utility_meter:
  water_monthly:
    source: sensor.erie_watertreatment_total_volume
    cycle: monthly
  water_yearly:
    source: sensor.erie_watertreatment_total_volume
    cycle: yearly
```

Dashboard
---------

<img src="img/dashboard-status.png" alt="Today, this month and this year, with softener status" width="420">

| | |
|---|---|
| ![Last 24 hours](img/chart-last-24-hours.png) | ![Last 30 days](img/chart-last-30-days.png) |
| ![Per year](img/chart-per-year.png) | ![Salt per month](img/chart-salt-per-month.png) |

This dashboard uses built-in cards only. Replace `735` with your device id.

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
          - entity: sensor.erie_watertreatment_warnings
            state_not: "unknown"
        row:
          entity: sensor.erie_watertreatment_warnings
          name: Warnings
      - entity: sensor.erie_watertreatment_flow_rate
        name: Flow now
      - entity: sensor.erie_watertreatment_remaining_capacity
      - entity: sensor.erie_watertreatment_days_until_regeneration
        name: Forced regeneration in
      - entity: sensor.erie_watertreatment_last_regeneration
        format: relative
      - entity: binary_sensor.erie_watertreatment_low_salt
      - entity: binary_sensor.erie_watertreatment_holiday_mode
      - entity: sensor.erie_watertreatment_last_maintenance
        name: Last service
        format: date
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

"Today" uses the total volume sensor, which is current to the last poll. The charts use the imported
history, which is two hours behind but complete.

Automations
-----------

### Notify when salt is low

```yaml
- alias: Water softener salt low
  triggers:
    - trigger: state
      entity_id: binary_sensor.erie_watertreatment_low_salt
      to: "on"
  actions:
    - action: notify.mobile_app_my_phone
      data:
        message: "🧂 The water softener needs salt"
```

### Remind about the yearly service

The softener should be serviced once a year. This template sensor counts down from the last service:

```yaml
template:
  - sensor:
      - name: Water softener service due
        unique_id: erie_service_due
        device_class: timestamp
        state: >
          {% set last = states('sensor.erie_watertreatment_last_maintenance') | as_datetime(none) %}
          {{ (last + timedelta(days=365)).isoformat() if last else none }}
```

Show it with `format: relative` in an entities card ("in 9 months"), or trigger an automation a month
before it is due.

Upgrading from 1.0.x
--------------------

- Entity IDs are unchanged. The entities now belong to a device and can be renamed in the UI.
- `binary_sensor.erie_watertreatment_low_salt` reports `on`/`off` instead of `True`/`False`. Update
  automations that check `state: 'True'`.
- `last_regeneration` and `last_maintenance` are timestamp sensors. You can show them with
  `format: relative` or `format: date` instead of formatting templates.
- A `utility_meter` should use `total_volume` as its source, not `flow`.
- Home Assistant may warn that the unit of `sensor.erie_watertreatment_nr_regenerations` doesn't match its
  statistics. Open **Developer tools → Statistics**, find Regenerations and choose **Fix issue**.
- The old README examples used `custom:mini-graph-card` with the `flow` sensor. The dashboard above
  replaces them with built-in cards.

Troubleshooting
---------------

- **Entities are unavailable for a moment after a restart:** this should no longer happen. When the
  saved Erie Connect session has expired, the integration signs in again and retries in the same poll.
- **No history:** check **Developer tools → Statistics** for `erie_watertreatment:` statistics. The first
  import takes 2–3 minutes after start. Failures are logged as `importing water history failed`.
- **More detail:** enable debug logging:

  ```yaml
  logger:
    logs:
      custom_components.erie_watertreatment: debug
  ```

  The logs never include API responses or credentials.

How it works
------------

The integration polls the Erie Connect cloud every 2 minutes:

| Endpoint | Used for |
|---|---|
| `info` | total volume, regenerations, last regeneration and service, serial, firmware |
| `dashboard` | warnings, capacity until regeneration, days until regeneration, holiday mode |
| `flow` | current flow rate |
| `settings` | water hardness |
| `graphs/year`, `graphs/month`, `graphs/day` | water history (monthly, daily and hourly, in UTC) |
| `regenerations` | every regeneration with the salt it used |

If the `flow` or `settings` request fails, the other entities still update.

Development
-----------

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
```

The tests use `pytest-homeassistant-custom-component` with the Erie Connect API mocked. They cover the
entities, re-login, statistics and the history import.

Authors
-------

This Home Assistant integration was written by [Tomasz Gebarowski](gebarowski@gmail.com).
