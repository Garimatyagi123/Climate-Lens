from datetime import datetime, timezone
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from . import db


def utcnow(): return datetime.now(timezone.utc)

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(180), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(30), nullable=False, default='researcher')
    active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    def set_password(self, password): self.password_hash = generate_password_hash(password)
    def check_password(self, password): return check_password_hash(self.password_hash, password)

class Dataset(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(180), nullable=False)
    description = db.Column(db.Text, default='')
    source = db.Column(db.String(100), nullable=False)
    source_url = db.Column(db.String(500), default='')
    location = db.Column(db.String(120), default='')
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    temporal_resolution = db.Column(db.String(30), default='Monthly')
    start_date = db.Column(db.String(10), default='')
    end_date = db.Column(db.String(10), default='')
    row_count = db.Column(db.Integer, default=0)
    is_synthetic = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    observations = db.relationship('Observation', backref='dataset', cascade='all, delete-orphan')

class Observation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    dataset_id = db.Column(db.Integer, db.ForeignKey('dataset.id'), nullable=False, index=True)
    date = db.Column(db.String(10), nullable=False, index=True)
    t2m = db.Column(db.Float)
    t2m_max = db.Column(db.Float)
    t2m_min = db.Column(db.Float)
    rh2m = db.Column(db.Float)
    precipitation = db.Column(db.Float)
    wind_speed = db.Column(db.Float)

class Experiment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    dataset_id = db.Column(db.Integer, db.ForeignKey('dataset.id'), nullable=False)
    algorithm = db.Column(db.String(80), nullable=False)
    parameters = db.Column(db.Text, default='{}')
    metrics = db.Column(db.Text, default='{}')
    summary = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    user = db.relationship('User')
    dataset = db.relationship('Dataset')

class AuditLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    user = db.relationship('User')
    action = db.Column(db.String(120), nullable=False)
    detail = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
