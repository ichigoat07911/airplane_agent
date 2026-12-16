import models
# Only bootstrap MySQL when the configured database is missing.
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from initsql import engine,Base

# create_all leaves existing tables unchanged. For older MySQL installations,
# run migrate_inventory.py separately after reviewing the schema changes.
def init_table():
    print("create tables in Mysql if they are not present")
    try:
        Base.metadata.create_all(bind=engine)
    except OperationalError as exc:
        if exc.orig.args[0] != 1049:  # MySQL unknown database
            raise
        # Connect without selecting a database and safely quote the configured name.
        server = create_engine(engine.url._replace(database=None))
        try:
            with server.connect() as conn:
                name = conn.dialect.identifier_preparer.quote_identifier(engine.url.database)
                conn.exec_driver_sql(f"CREATE DATABASE IF NOT EXISTS {name}")
        finally:
            server.dispose()
        Base.metadata.create_all(bind=engine)
    print("tables of schedule and bookings created succesfully")

if __name__=="__main__":
    init_table()

