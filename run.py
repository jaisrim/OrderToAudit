from app import create_app
from app.extensions import db
from app.seed import seed_benchmark_data

app = create_app()


def ensure_initialized():
    with app.app_context():
        db.create_all()
        seed_benchmark_data(reset=False)


if __name__ == "__main__":
    ensure_initialized()
    app.run(host="0.0.0.0", port=5000, debug=True)
