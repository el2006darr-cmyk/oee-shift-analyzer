from argparse import ArgumentParser
from os import getenv
from pathlib import Path

from data_processing.csv_schema import read_shift_batch
from data_processing.postgres_shifts import import_batches


def main():
    parser = ArgumentParser(description="Validate and import seven-file shift batches into PostgreSQL.")
    parser.add_argument("directories", metavar="CSV_DIR", type=Path, nargs="*")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--validate-only", action="store_true", help="check CSV files without writing to PostgreSQL")
    mode.add_argument("--init-only", action="store_true", help="create the PostgreSQL schema without importing CSV data")
    args = parser.parse_args()
    if args.init_only == bool(args.directories):
        parser.error("provide at least one CSV_DIR or use --init-only by itself")

    try:
        batches = (read_shift_batch(directory) for directory in args.directories)
        if args.validate_only:
            print(f"Validated shifts: {sum(len(batch) for batch in batches)}")
            return

        dsn = getenv("OEE_DATABASE_URL")
        if not dsn:
            parser.error("set OEE_DATABASE_URL to the PostgreSQL connection string")

        import psycopg

        try:
            inserted, skipped = import_batches(dsn, batches)
        except psycopg.Error:
            parser.exit(1, "PostgreSQL import failed. Check the database connection and write permissions.\n")
        print(f"Imported: {inserted}, already present: {skipped}")
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
