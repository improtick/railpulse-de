# Glossary

German rail and domain terms used in RailPulse DE, with the column or table they map to.
Column-level descriptions live in the dbt docs (Segments 09 and 10).

| Term (German) | English | Meaning here | Where |
| --- | --- | --- | --- |
| Betriebstag | Service day | Date of the planned time in Europe/Berlin; a train planned at 23:50 stays on that day even if it runs after midnight | `date_key` |
| EVA-Nummer | EVA number | DB's 7-digit station ID, the business key of a station in every source | `eva`, `dim_station.eva` |
| DS100 / RL100 | Station code | Short operating code of a station (e.g. `FF` for Frankfurt Hbf) | `dim_station.ds100` |
| Fernverkehr (FV) | Long-distance traffic | ICE, IC, EC trains | `dim_train_line.product_class` |
| Regionalverkehr (RV) | Regional traffic | RE, RB and S-Bahn trains | `dim_train_line.product_class` |
| Gattung | Train category | ICE, IC, RE, RB, S, ... | `dim_train_line.category` |
| Linie | Line | Line name such as `RE 1` or `S 8` | `dim_train_line.line` |
| Fahrt | Journey | One train run on one service day | `journey_id` |
| Halt | Stop | A journey at one station; has an arrival and/or a departure | `fct_stop_event` |
| Ankunft / Abfahrt | Arrival / departure | The two kinds of stop event | `kind` |
| Soll / Ist | Planned / actual | Timetable time vs. real time | `planned_time_key`, `actual_time_key` |
| Prognose | Forecast | An expected time before the train is there; replaced until it becomes real | `time_type = PREVIEW` |
| Gleis | Platform | Planned and actual platform | `planned_platform`, `actual_platform` |
| Ausfall | Cancellation | A planned stop that did not happen | `is_cancelled` |
| Zusatzhalt | Additional stop | A stop that was not in the timetable | `is_additional` |
| Ersatzzug | Replacement train | A train running instead of a cancelled one | history `is_replacement_train` |
| Pünktlichkeitsquote | Punctuality rate | Arrivals with delay under 6:00 min ÷ all non-cancelled arrivals | metric view |
| Hauptverkehrszeit (HVZ) | Peak hours | 06:00–09:00 and 16:00–19:00 on weekdays, Europe/Berlin | `dim_time_of_day.is_peak` |
| Fahrgastrechte | Passenger rights | Compensation of 25 % of the ticket price from 60 min delay, 50 % from 120 min | `dim_delay_band`, `fct_claim` |
| Entschädigung | Compensation | The EUR amount paid on a claim | `compensation_eur` |
| Bundesland | Federal state | State of a DWD weather station | `dim_weather_station.state` |
| Stundenwerte | Hourly values | DWD's hourly observations (temperature, precipitation) | `fct_weather_hourly` |
| Datenschutz-Grundverordnung (DSGVO) | GDPR | EU data protection law; the rules this platform follows | `docs/governance.md` |
| Recht auf Löschung | Right to erasure | A person can ask for their data to be deleted (Art. 17) | `make gdpr-erase`, job `rpde-gdpr` |
| Löschkonzept | Deletion concept | Which data is kept how long and deleted by what | `docs/governance.md` |
| Verzeichnis von Verarbeitungstätigkeiten (VVT) | Record of processing activities | Required list of every processing of personal data (Art. 30) | `docs/governance.md` |
| Technische und organisatorische Maßnahmen (TOMs) | Technical and organisational measures | Security measures for personal data (Art. 32) | `docs/governance.md` |
| Pseudonymisierung | Pseudonymisation | Replacing identifiers with salted hashes; still personal data under GDPR | `customer_hash`, `iban_hash` |
| Anonymisierung | Anonymisation | Removing the link to a person for good; what erasure does to a customer row | `customer-<id>@erased.invalid` |
| Verjährungsfrist | Limitation period | 3 years for claims (§195 BGB); basis of the retention rule | `RETENTION_YEARS` |
