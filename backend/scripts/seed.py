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
        for model, filename in ((Restaurant, "restaurants.json"), (Dish, "dishes.json")):
            # One query fetches every row that is already saved.
            existing = {row.id: row for row in session.scalars(select(model))}
            for data in load(filename):
                if data["id"] in existing:
                    session.merge(model(**data))  # update, no extra query
                else:
                    session.add(model(**data))  # insert, sent later in batches
            session.flush()  # restaurants must be saved before dishes

    with Session(engine) as session:
        for model in (Restaurant, Dish):
            count = session.scalar(select(func.count()).select_from(model))
            print(model.__tablename__, count)


if __name__ == "__main__":
    seed()