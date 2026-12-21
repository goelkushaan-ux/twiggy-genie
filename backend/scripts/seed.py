import json
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import Base, engine
from app.models import Dish, Restaurant

DATA = Path(__file__).resolve().parents[2] / "data"


def load(filename):
    return json.loads((DATA / filename).read_text(encoding="utf-8"))


def seed():
    Base.metadata.create_all(engine)  # creates only the tables that are missing

    # "begin" = one transaction: everything is saved, or nothing is.
    with Session(engine) as session, session.begin():
        # Load existing rows once, so merge() does not query the database per row.
        existing_r = session.scalars(select(Restaurant)).all()
        existing_d = session.scalars(select(Dish)).all()

        # merge() = insert if the ID is new, update if it exists. Safe to run again.
        for row in load("restaurants.json"):
            session.merge(Restaurant(**row))
        session.flush()  # restaurants must exist before dishes point to them
        for row in load("dishes.json"):
            session.merge(Dish(**row))

    with Session(engine) as session:
        for model in (Restaurant, Dish):
            count = session.scalar(select(func.count()).select_from(model))
            print(model.__tablename__, count)


if __name__ == "__main__":
    seed()
