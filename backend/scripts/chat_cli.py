"""Talk to Genie in the terminal with the real Gemini: python -m scripts.chat_cli [diet] [city] [allergen,...]"""
import logging
import sys

from sqlalchemy.orm import Session

from app.agent.genie import Genie
from app.agent.llm import build_llm
from app.auth import create_token, user_for_token
from app.db import engine
from app.main import app  # noqa: F401  (creates tables and registers the tools)
from app.models import Cart, Restaurant, User
from sqlalchemy import func, select


def make_user(diet, city, allergens):
    with Session(engine) as s, s.begin():
        c, lat, lng = s.execute(select(func.min(Restaurant.city), func.avg(Restaurant.lat), func.avg(Restaurant.lng))
                                .where(func.lower(Restaurant.city) == city.lower())).one()
        user = User(diet=diet, allergens=allergens, city=c, lat=lat, lng=lng, address=f"{c} city centre", budget=500)
        s.add(user)
        s.flush()
        s.add(Cart(user_id=user.id, extra_allergens=[]))
        return user.id


def main():
    logging.basicConfig(level=logging.WARNING, format="  ! %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    diet = sys.argv[1] if len(sys.argv) > 1 else "veg"
    city = sys.argv[2] if len(sys.argv) > 2 else "Pune"
    allergens = sys.argv[3].split(",") if len(sys.argv) > 3 else []
    llm = build_llm()
    if llm is None:
        sys.exit("Set GEMINI_API_KEY or GROQ_API_KEY in backend/.env")
    genie = Genie(llm)
    user_id, session_id = make_user(diet, city, allergens), None
    print(f"Chatting as a {diet} customer in {city}, allergens {allergens}. Ctrl+C to stop.\n")
    while True:
        text = input("you> ")
        print("genie> ", end="")
        for event in genie.handle(user_id, session_id, text):
            if event["type"] == "session":
                session_id = event["session_id"]
            elif event["type"] == "text":
                print(event["delta"], end="", flush=True)
            elif event["type"] == "tool_call":
                print(f"\n  [{event['source']}] {event['name']} {event['args']}", flush=True)
            elif event["type"] == "tool_result" and not event["ok"]:
                print(f"  -> error: {event['error']}", flush=True)
            elif event["type"] == "done":
                print(f"\n  ({event['llm_calls']} AI calls, {event['tool_calls']} tool calls)")


if __name__ == "__main__":
    main()
