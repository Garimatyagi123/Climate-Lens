# ClimateLens — Climate Research & Analytics

A Flask-based climate-data research website with NASA POWER monthly data ingestion, a source-aware dataset catalogue, CSV uploads/exports, four exploratory analysis workflows, saved experiments, PDF experiment reports and five role-based account types.

## What is included

- Premium dark responsive interface.
- Public overview, authenticated dashboard, climate-data catalogue and research lab.
- NASA POWER monthly data for 15 Indian cities: Delhi, Mumbai, Bengaluru, Chennai, Kolkata, Hyderabad, Ahmedabad, Pune, Jaipur, Lucknow, Bhopal, Patna, Guwahati, Thiruvananthapuram and Srinagar.
- NASA variables: mean, maximum and minimum 2 m temperature, relative humidity, corrected precipitation and 2 m wind speed.
- Refreshable NASA data cache; existing monthly records are updated rather than duplicated.
- CSV upload, validation and export.
- Temperature anomaly exploration, Isolation Forest, K-Means clustering and time-ordered regression (linear or Random Forest).
- Per-user experiment history; Admin and Superadmin can view all experiments.
- Downloadable PDF experiment summaries.
- Superadmin, Admin, Dataset Admin, Researcher and Student roles.
- Account creation, role management, activation/deactivation and audit log.
- CSRF-protected POST logout and account actions.

## Data quality and scientific limitations

NASA POWER meteorological products are gridded/model-assimilated products, not direct local weather-station measurements. The requested point represents the gridded product at the selected coordinates. NASA POWER's meteorological spatial resolution is approximately 0.5° × 0.625°. The application records source, coordinates, coverage and monthly resolution.

The temperature anomaly workflow currently uses a pooled selected 20-year mean. It is explicitly exploratory and is **not** a month-of-year climatology or a publication-grade climate normal. Isolation Forest and K-Means are exploratory ML methods. Regression is a simple time-ordered holdout benchmark, not a guaranteed climate forecast. Verify data coverage, methods and assumptions before using results in formal research or publication.

The project does not fabricate missing NASA observations. The first preload requires internet access. If NASA POWER is unavailable, the application starts with an empty or previously cached catalogue and can be refreshed later.

## Windows setup (PowerShell)

Use Python 3.11. From the project directory:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip setuptools wheel
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and set a long random `SECRET_KEY`. Keep `.env` private and never commit it.

Create the first Superadmin account:

```powershell
flask --app run.py create-admin
```

Fetch NASA POWER data (internet required):

```powershell
flask --app run.py preload-nasa
```

Start the website:

```powershell
python run.py
```

Open http://127.0.0.1:5000. Stop the server with Ctrl+C. Logout is a POST form; use the Sign out button in the navigation.

## Roles

| Role | Main access |
|---|---|
| Superadmin | Full platform control; create Admin accounts; manage all roles and accounts; datasets, research and audit logs |
| Admin | Create Dataset Admin, Researcher and Student accounts; manage permitted accounts, datasets and operations; view all experiments |
| Dataset Admin | Refresh NASA data and upload/manage dataset ingestion; no research experiment or user-role administration |
| Researcher | Upload CSV datasets, run analysis, view and export own experiments |
| Student | Explore datasets, run analysis and view/export own experiments |

Public registration always creates a Student. Administrator accounts must be provisioned by an authorised administrator or the initial CLI command. Superadmin can manage other accounts without accessing their passwords.

## Deployment notes

The included `render.yaml` provides a starting point. Set a strong `SECRET_KEY`, use PostgreSQL for persistent database storage and configure a persistent/shared rate-limit backend such as Redis by setting `RATELIMIT_STORAGE_URI`. The default `memory://` limiter backend is suitable only for local development or a single-process test deployment. Do not use SQLite on ephemeral hosting for important user data. Configure persistent object/file storage before enabling large-scale uploads.

## Verification

Run:

```powershell
python -m compileall app run.py
python -m pytest -q
```

This package has been statically checked for Python syntax. Runtime tests and live NASA API retrieval must be run in your local Python environment with dependencies and internet access available.
