# Analyses: where, when and why trains are late

Six SQL analyses on the gold star schema answer the business question in
[requirements.md](requirements.md). Each is a dbt analysis in `transform/analyses/` (it uses
`ref()`, is linted, and creates no table); run one with `make dbt-show NAME=<file name>`.
Data: piebro history 31 Aug to 30 Nov 2026 (91 service days, 81.8M stop events) plus the
live OpenBoards days. Arrival punctuality = arrivals under 6 minutes late / final arrivals.

| Analysis | SQL pattern | Question |
| --- | --- | --- |
| `severe_delay_pareto` | `rank()`, running total with `sum() over (... rows between unbounded preceding and current row)` | Do a few stations cause most 60+ minute delays? |
| `delay_gained_along_route` | `lag()` over each train run | Where is delay created, not just passed on? |
| `bad_day_streaks` | gaps and islands (`date - row_number()`) | Which stations are chronically bad? |
| `disruption_episodes` | sessionisation (`lag()` gap flag + running `sum()`) | When and where do disruptions cluster? |
| `punctuality_week_over_week` | period over period with `lag()` and a gap guard | Is it getting better or worse? |
| `weather_impact` | as-of join stop event → station → nearest DWD station → hour | Does rain or frost make trains late? |

## Findings

**1. Severe delays are spread across the network.** The 20 stations with the most arrivals
60+ minutes late account for only 25 % of all such arrivals (Düsseldorf Hbf 1,291, Berlin
Hbf (tief) 1,290, Duisburg Hbf 984, Frankfurt(Main)Hbf 750, München Hbf 687). Fixing a few
hot spots would not move the national figure; the operations manager needs a line or
corridor view, not a station list.

**2. Delay is created at a few places.** Comparing each arrival with the previous arrival
of the same train run: trains gain most at Emmerich-Elten (+5.3 min on average, the border
crossing from the Netherlands), Warthausen (+3.9) and Dortmund-Kurl (+3.6); among the large
hubs at Bielefeld Hbf (+3.0), Fulda (+2.7) and Gelsenkirchen Hbf (+2.4).

**3. Some stations are bad every day.** 12 stations stayed under 80 % arrival punctuality
on all 91 days, among them Bielefeld Hbf (52.8 % on average), Fulda (53.6 %), München Hbf
(56.7 %) and Düsseldorf Hbf (61.7 %). These are structural problems, not incidents.

**4. Disruptions.** A real incident stands out on 3 Nov 2026, 14:40 to 23:16 (Berlin
time), at Stuttgart Hbf (tief), Stadtmitte and Feuersee at the same time: the S-Bahn trunk
line, about 180 late arrivals at each. At Düsseldorf Hbf the 30-minute rule merges almost
every day into one episode (about 200 late arrivals from early morning to midnight): at a
hub with a train every few minutes, a fixed gap measures "late all day", not an incident.

**5. Week over week.** Fernverkehr arrival punctuality ranged from 44.1 % to 55.9 %,
Regionalverkehr from 78.1 % to 82.4 %, buses from 93 % to 98 %. The largest swing was
Fernverkehr +8.2 percentage points in the week of 28 Sep.

**6. Weather.** Punctuality falls from 84.3 % in dry hours to 81.0 % in light rain, 78.8 %
in medium and 78.2 % in heavy rain; average delay rises from 3.1 to 4.2 minutes. Frost
(81.7 %) and heat above 25 °C (80.0 %) are also worse than mild hours (84.1 %). 0.4 % of
arrivals have no weather value at the nearest station.

## Limits

- Three months of history plus a few live days: no seasonal comparison, winter is missing.
- Weather and delay correlate; season, time of day and traffic volume also differ between
  the bands, so this is not a causal effect.
- Station-level punctuality counts every stop, so Fernverkehr looks worse than DB's
  published figure, which counts each train at its stations with a different weighting.
- Stops whose EVA number is missing from the station file (0.54 % of events) are in the
  totals but not in any station row.
- A bad-day streak ends on a day with fewer than 50 arrivals; streaks of 91 days are capped
  by the data window.
