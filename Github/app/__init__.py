import os
from pathlib import Path
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from dotenv import load_dotenv

load_dotenv()
db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()
csrf = CSRFProtect()
limiter = Limiter(key_func=get_remote_address, default_limits=[], storage_uri=os.getenv("RATELIMIT_STORAGE_URI", "memory://"))


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.update(
        SECRET_KEY=os.getenv('SECRET_KEY', 'dev-only-change-this-key'),
        SQLALCHEMY_DATABASE_URI=os.getenv('DATABASE_URL', 'sqlite:///climatelens.db'),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        MAX_CONTENT_LENGTH=20 * 1024 * 1024,
        UPLOAD_FOLDER=str(Path(app.instance_path) / 'uploads'),
        DEBUG=os.getenv('FLASK_DEBUG', '0') == '1',
        NASA_POWER_AUTOLOAD=os.getenv('NASA_POWER_AUTOLOAD', '1') == '1',
    )
    if test_config:
        app.config.update(test_config)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    Path(app.config['UPLOAD_FOLDER']).mkdir(parents=True, exist_ok=True)
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    login_manager.login_message_category = 'info'
    csrf.init_app(app)
    limiter.init_app(app)

    from .models import User, Dataset, Observation, Experiment, AuditLog
    from .auth import bp as auth_bp
    from .routes import bp as main_bp
    from .admin_routes import bp as admin_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(admin_bp)
    @login_manager.user_loader
    def load_user(user_id):
        user = db.session.get(User, int(user_id))
        return user if user and user.active else None

    with app.app_context():
        db.create_all()
        if app.config['NASA_POWER_AUTOLOAD'] and Dataset.query.filter_by(source='NASA POWER').count() == 0:
            try:
                from .services import preload_india_power
                preload_india_power()
            except Exception as exc:
                app.logger.warning('NASA POWER preload skipped: %s', exc)

    import click
    from .models import User
    @app.cli.command('create-admin')
    @click.option('--name', prompt='Administrator name')
    @click.option('--email', prompt='Administrator email')
    @click.option('--password', prompt=True, hide_input=True, confirmation_prompt=True)
    def create_admin(name, email, password):
        if User.query.filter_by(email=email.lower()).first():
            click.echo('An account with that email already exists.'); return
        user=User(name=name,email=email.lower(),role='superadmin'); user.set_password(password)
        db.session.add(user); db.session.commit(); click.echo('Super administrator created.')

    @app.cli.command('preload-nasa')
    def preload_nasa():
        """Fetch and cache monthly NASA POWER data for five Indian cities."""
        from .services import preload_india_power
        count=preload_india_power(); click.echo(f'Added {count} new NASA POWER datasets.')

    return app
