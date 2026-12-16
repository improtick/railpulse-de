# Astro Runtime 3.3 (Airflow 3.3.2) on Python 3.12, the version the railpulse code and
# Databricks serverless use. Runtime 3.4 supports only Python 3.13+ (ADR-0012).
FROM astrocrpublic.azurecr.io/runtime:3.3-13-python-3.12

# dbt and the railpulse jobs get their own virtualenvs: their pins (pydantic, httpx, azure-*)
# differ from Airflow's constraints, and tasks call them as programs, never import them.
# The inputs in include/build/ come from `make airflow-build`, exported from the uv lock files
# with hashes, so pip installs exactly the locked versions and checks every download.
RUN python -m venv dbt_venv \
 && env -u PIP_CONSTRAINT dbt_venv/bin/pip install --no-cache-dir -r include/build/dbt-requirements.txt
RUN python -m venv railpulse_venv \
 && env -u PIP_CONSTRAINT railpulse_venv/bin/pip install --no-cache-dir -r include/build/railpulse-requirements.txt \
 && env -u PIP_CONSTRAINT railpulse_venv/bin/pip install --no-cache-dir --no-deps include/build/railpulse-*.whl

# The dbt project is baked into the image like a deployment artifact, with its packages and a
# parsed manifest, so Cosmos draws the task graph without running dbt when it parses the DAG.
RUN cp -R include/build/transform dbt_project \
 && cd dbt_project \
 && ../dbt_venv/bin/dbt deps --profiles-dir ../include/dbt \
 && ../dbt_venv/bin/dbt parse --profiles-dir ../include/dbt
