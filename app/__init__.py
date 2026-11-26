import os

import click
from flask import Flask, render_template

from app.config import Config
from app.extensions import csrf, db, login_manager, migrate
from app.models import User


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)

    os.makedirs(app.instance_path, exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)
    migrate.init_app(app, db)

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    # Register blueprints
    from app.routes.auth import auth_bp
    from app.routes.billing import billing_bp
    from app.routes.dashboard import dashboard_bp
    from app.routes.inventory import inventory_bp
    from app.routes.masters import masters_bp
    from app.routes.production import production_bp
    from app.routes.purchases import purchases_bp
    from app.routes.reports import reports_bp
    from app.routes.sales import sales_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(masters_bp)
    app.register_blueprint(purchases_bp)
    app.register_blueprint(production_bp)
    app.register_blueprint(inventory_bp)
    app.register_blueprint(sales_bp)
    app.register_blueprint(billing_bp)
    app.register_blueprint(reports_bp)

    @app.context_processor
    def inject_factory_context():
        from app.services.billing import is_customer_inter_state

        return {
            "factory_name": app.config.get("FACTORY_NAME", ""),
            "factory_state": app.config.get("FACTORY_STATE", "Tamil Nadu"),
            "factory_state_code": app.config.get("FACTORY_STATE_CODE", "33"),
            "factory_gstin": app.config.get("FACTORY_GSTIN", ""),
            "variance_tolerance_pct": app.config.get("VARIANCE_TOLERANCE_PCT", 3.0),
            "is_inter_state_customer": is_customer_inter_state,
        }

    @app.errorhandler(403)
    def forbidden(_err):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def server_error(_err):
        db.session.rollback()
        return render_template("errors/500.html"), 500

    @app.cli.command("seed")
    @click.option("--reset", is_flag=True, help="Drop and recreate all tables before seeding.")
    def cli_seed(reset: bool):
        """Initialize database and load benchmark master data."""
        from app.seed import seed_benchmark_data

        db.create_all()
        seed_benchmark_data(reset=reset)
        click.echo("Database seeded with benchmark master data and demo accounts.")

    return app
