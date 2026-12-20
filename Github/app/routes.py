import io
import json
import re

import numpy as np
import pandas as pd
from flask import Blueprint, Response, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from sklearn.cluster import KMeans
from sklearn.ensemble import IsolationForest, RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score, silhouette_score

from . import db
from .models import AuditLog, Dataset, Experiment, Observation
from .permissions import permission_required, has_permission
from .services import dataframe_for, preload_india_power

bp = Blueprint("main", __name__)


def _visible_experiments_query():
    query = Experiment.query.order_by(Experiment.created_at.desc())
    if current_user.role not in ("admin", "superadmin"):
        query = query.filter_by(user_id=current_user.id)
    return query


@bp.route("/")
def index():
    stats = {
        "datasets": Dataset.query.count(),
        "observations": db.session.query(db.func.coalesce(db.func.sum(Dataset.row_count), 0)).scalar(),
        "experiments": Experiment.query.count(),
    }
    return render_template("landing.html", stats=stats)


@bp.route("/dashboard")
@login_required
def dashboard():
    datasets = Dataset.query.order_by(Dataset.location).all()
    total_obs = sum(d.row_count or 0 for d in datasets)
    latest = _visible_experiments_query().limit(6).all()
    return render_template("dashboard.html", datasets=datasets, total_obs=total_obs, latest=latest, experiment_count=Experiment.query.count() if current_user.role in ("admin", "superadmin") else Experiment.query.filter_by(user_id=current_user.id).count())


@bp.route("/datasets")
@login_required
def datasets():
    return render_template("datasets.html", datasets=Dataset.query.order_by(Dataset.location).all())


@bp.route("/datasets/refresh", methods=["POST"])
@permission_required("manage_datasets")
def refresh_data():
    try:
        count = preload_india_power()
        flash(f"NASA POWER refresh complete. {count} new location dataset(s) added; existing records were updated.", "success")
    except Exception as exc:
        flash(f"NASA POWER could not be reached. Your saved data has been retained. Details: {exc}", "danger")
    return redirect(url_for("main.datasets"))


@bp.route("/datasets/<int:dataset_id>/data.csv")
@login_required
def export_dataset(dataset_id):
    dataset = db.session.get(Dataset, dataset_id)
    if not dataset:
        abort(404)
    frame = dataframe_for(dataset_id)
    safe_location = re.sub(r"[^a-zA-Z0-9_-]+", "_", dataset.location or "dataset").strip("_")
    return Response(
        frame.to_csv(index=False), mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="climatelens_{safe_location}.csv"'},
    )


@bp.route("/upload", methods=["GET", "POST"])
@permission_required("upload_datasets")
def upload():
    if request.method == "POST":
        uploaded = request.files.get("file")
        name = request.form.get("name", "").strip()
        if not uploaded or not uploaded.filename.lower().endswith(".csv") or not name:
            flash("Provide a dataset name and a CSV file.", "danger")
            return redirect(url_for("main.upload"))
        try:
            frame = pd.read_csv(uploaded)
            frame.columns = [str(c).strip() for c in frame.columns]
            date_col = next((c for c in ["date", "DATE", "time", "datetime"] if c in frame.columns), None)
            temp_col = next((c for c in ["t2m", "T2M", "avg_temperature_c", "temperature"] if c in frame.columns), None)
            if not date_col or not temp_col:
                raise ValueError("CSV needs a date column and a temperature column (date + t2m/T2M/temperature).")
            if len(frame) > 100000:
                raise ValueError("This upload exceeds the 100,000-row limit.")
            valid_dates = pd.to_datetime(frame[date_col], errors="coerce")
            valid = valid_dates.notna()
            if not valid.any():
                raise ValueError("No valid dates were found in the CSV.")
            frame = frame.loc[valid].copy()
            valid_dates = valid_dates.loc[valid]

            def number(row, candidates):
                column = next((candidate for candidate in candidates if candidate in frame.columns), None)
                if not column or pd.isna(row[column]):
                    return None
                try:
                    value = float(row[column])
                    return value if np.isfinite(value) else None
                except (ValueError, TypeError):
                    return None

            dataset = Dataset(
                name=name,
                description=request.form.get("description", "User uploaded CSV"),
                source="User upload",
                location=request.form.get("location", "").strip() or "Uploaded dataset",
                temporal_resolution="User supplied",
                start_date=valid_dates.min().strftime("%Y-%m-%d"),
                end_date=valid_dates.max().strftime("%Y-%m-%d"),
                row_count=len(frame),
                is_synthetic=False,
            )
            db.session.add(dataset)
            db.session.flush()
            for position, (_, row) in enumerate(frame.iterrows()):
                db.session.add(Observation(
                    dataset_id=dataset.id,
                    date=valid_dates.iloc[position].strftime("%Y-%m-%d"),
                    t2m=number(row, [temp_col]),
                    t2m_max=number(row, ["t2m_max", "T2M_MAX", "max_temperature_c"]),
                    t2m_min=number(row, ["t2m_min", "T2M_MIN", "min_temperature_c"]),
                    rh2m=number(row, ["rh2m", "RH2M", "humidity_percent"]),
                    precipitation=number(row, ["precipitation", "PRECTOTCORR", "rainfall_mm"]),
                    wind_speed=number(row, ["wind_speed", "WS2M"]),
                ))
            db.session.add(AuditLog(user_id=current_user.id, action="dataset_upload", detail=name))
            db.session.commit()
            flash(f"Imported {len(frame)} valid observations.", "success")
            return redirect(url_for("main.datasets"))
        except Exception as exc:
            db.session.rollback()
            flash(f"Upload failed: {exc}", "danger")
    return render_template("upload.html")


@bp.route("/analysis")
@permission_required("run_analysis")
def analysis():
    return render_template("analysis.html", datasets=Dataset.query.order_by(Dataset.location).all())


@bp.route("/api/analyze", methods=["POST"])
@permission_required("run_analysis")
def analyze():
    payload = request.get_json(silent=True) or {}
    try:
        dataset_id = int(payload.get("dataset_id", 0))
    except (TypeError, ValueError):
        return jsonify(error="Choose a valid dataset."), 400
    algorithm = payload.get("algorithm", "anomaly")
    dataset = db.session.get(Dataset, dataset_id)
    if not dataset:
        return jsonify(error="Dataset not found."), 404

    frame = dataframe_for(dataset_id).dropna(subset=["t2m"]).copy()
    if len(frame) < 12:
        return jsonify(error="At least 12 valid temperature observations are required."), 400

    metrics, result, params = {}, [], {}
    try:
        if algorithm == "anomaly":
            baseline = int(payload.get("baseline", 2001))
            if baseline < 1900 or baseline > 2100:
                raise ValueError("Baseline year must be between 1900 and 2100.")
            dates = pd.to_datetime(frame.date)
            years = dates.dt.year
            base = frame.loc[(years >= baseline) & (years < baseline + 20), "t2m"]
            if len(base) < 6:
                base = frame.t2m
            climatology = base.mean()
            frame["anomaly"] = frame.t2m - climatology
            result = frame[["date", "t2m", "anomaly"]].replace({np.nan: None}).to_dict("records")
            metrics = {"baseline_mean_c": round(float(climatology), 3), "mean_anomaly_c": round(float(frame.anomaly.mean()), 3), "max_anomaly_c": round(float(frame.anomaly.max()), 3), "min_anomaly_c": round(float(frame.anomaly.min()), 3)}
            params = {"baseline_start_year": baseline, "baseline_note": "Exploratory pooled 20-year mean; not a month-of-year climatology."}
        elif algorithm == "isolation_forest":
            contamination = float(payload.get("contamination", 0.05))
            if not 0.01 <= contamination <= 0.25:
                raise ValueError("Contamination must be between 0.01 and 0.25.")
            cols = [c for c in ["t2m", "t2m_max", "t2m_min", "rh2m", "precipitation", "wind_speed"] if frame[c].notna().sum() >= 12]
            X = frame[cols].copy().fillna(frame[cols].median())
            labels_model = IsolationForest(contamination=contamination, random_state=42)
            labels = labels_model.fit_predict(X)
            frame["anomaly_flag"] = labels == -1
            frame["anomaly_score"] = labels_model.decision_function(X)
            result = frame[["date", "t2m", "anomaly_flag", "anomaly_score"]].to_dict("records")
            metrics = {"flagged_observations": int((labels == -1).sum()), "observations": len(frame), "features_used": cols}
            params = {"contamination": contamination}
        elif algorithm == "kmeans":
            requested = int(payload.get("clusters", 3))
            k = max(2, min(requested, 8, len(frame) - 1))
            X = frame[["t2m"]]
            model = KMeans(n_clusters=k, n_init=10, random_state=42)
            labels = model.fit_predict(X)
            frame["cluster"] = labels
            result = frame[["date", "t2m", "cluster"]].to_dict("records")
            metrics = {"clusters": k, "inertia": round(float(model.inertia_), 4), "silhouette": round(float(silhouette_score(X, labels)), 4) if len(set(labels)) > 1 and len(frame) > k else None}
            params = {"clusters": k, "features": ["t2m"]}
        elif algorithm == "regression":
            frame["time_index"] = np.arange(len(frame))
            X, y = frame[["time_index"]], frame.t2m
            split = max(1, int(len(frame) * 0.8))
            if len(frame) - split < 2:
                split = len(frame) - 2
            X_train, X_test, y_train, y_test = X.iloc[:split], X.iloc[split:], y.iloc[:split], y.iloc[split:]
            model_name = payload.get("model", "linear")
            model = RandomForestRegressor(n_estimators=150, random_state=42) if model_name == "random_forest" else LinearRegression()
            model.fit(X_train, y_train)
            predictions = model.predict(X_test)
            metrics = {"mae_c": round(float(mean_absolute_error(y_test, predictions)), 4), "rmse_c": round(float(np.sqrt(mean_squared_error(y_test, predictions))), 4), "r2": round(float(r2_score(y_test, predictions)), 4) if len(y_test) > 1 else None, "test_observations": len(y_test)}
            result = [{"date": str(frame.iloc[i].date), "actual": round(float(actual), 3), "predicted": round(float(predicted), 3)} for i, (actual, predicted) in enumerate(zip(y_test, predictions), start=split)]
            params = {"model": model_name, "test_size": round(len(y_test) / len(frame), 3), "shuffle": False}
        else:
            return jsonify(error="Unknown algorithm."), 400
    except (ValueError, TypeError) as exc:
        return jsonify(error=str(exc)), 400

    experiment = Experiment(
        user_id=current_user.id,
        dataset_id=dataset.id,
        algorithm=algorithm,
        parameters=json.dumps(params),
        metrics=json.dumps(metrics),
        summary=f"{algorithm} analysis on {dataset.location}",
    )
    db.session.add(experiment)
    db.session.add(AuditLog(user_id=current_user.id, action="experiment_created", detail=f"{algorithm}: {dataset.location}"))
    db.session.commit()
    return jsonify(algorithm=algorithm, metrics=metrics, rows=result[:500], experiment_id=experiment.id)


@bp.route("/experiments")
@login_required
def experiments():
    return render_template("experiments.html", experiments=_visible_experiments_query().all())


@bp.route("/experiments/<int:experiment_id>/report.pdf")
@login_required
def experiment_report(experiment_id):
    experiment = db.session.get(Experiment, experiment_id)
    if not experiment:
        abort(404)
    if experiment.user_id != current_user.id and current_user.role not in ("admin", "superadmin"):
        abort(403)
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=42, leftMargin=42, topMargin=42, bottomMargin=42)
    styles = getSampleStyleSheet()
    story = [Paragraph("ClimateLens — Experiment Report", styles["Title"]), Spacer(1, 14)]
    details = [
        ["Experiment", str(experiment.id)], ["Researcher", experiment.user.name],
        ["Dataset", experiment.dataset.name], ["Location", experiment.dataset.location],
        ["Source", experiment.dataset.source], ["Algorithm", experiment.algorithm],
        ["Created", experiment.created_at.strftime("%d %b %Y %H:%M UTC")],
        ["Summary", experiment.summary or "—"],
    ]
    table = Table(details, colWidths=[105, 360])
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#e8f3ef")), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd8d2")), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("PADDING", (0, 0), (-1, -1), 7)]))
    story.extend([table, Spacer(1, 16), Paragraph("Parameters", styles["Heading2"]), Paragraph(experiment.parameters or "{}", styles["Code"]), Spacer(1, 10), Paragraph("Evaluation metrics", styles["Heading2"]), Paragraph(experiment.metrics or "{}", styles["Code"]), Spacer(1, 16), Paragraph("Interpretation note", styles["Heading2"]), Paragraph("This report records an exploratory computational experiment. Model outputs are not causal attribution or guaranteed forecasts. Review source documentation, data quality and method assumptions before formal research use.", styles["BodyText"])])
    doc.build(story)
    buffer.seek(0)
    return Response(buffer.getvalue(), mimetype="application/pdf", headers={"Content-Disposition": f"attachment; filename=climatelens_experiment_{experiment.id}.pdf"})
