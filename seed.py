import argparse

from app import create_app
from app.extensions import db
from app.seed import seed_benchmark_data


def main():
    parser = argparse.ArgumentParser(description="Seed Order-to-Audit database with benchmark data.")
    parser.add_argument("--reset", action="store_true", help="Drop and recreate all tables first.")
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        db.create_all()
        seed_benchmark_data(reset=args.reset)
        print("Seed completed successfully (Section 5 benchmark master data + demo users).")


if __name__ == "__main__":
    main()
