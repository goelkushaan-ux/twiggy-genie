"""Genie with a scripted AI in place of Gemini: we test OUR rules, whatever the AI tries."""
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent import genie as genie_module
from app.agent.genie import Genie, age_history, llm_view
from app.agent.guards import extract_allergens, extract_budget, extract_diet, is_checkout, is_no, is_yes
from app.agent.llm import Event, LLMUnavailable
from app.db import engine
from app.models import Cart, ChatSession, Dish, Order, Restaurant, User
from app.services import cart as carts

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


class ScriptedAI:
    """Each entry of the script is one AI turn: a list of ('text', s) or ('call', name, args)."""

    def __init__(self, *turns, fail=False):
        self.turns, self.fail, self.seen = list(turns), fail, []

    def stream(self, system, history, tools):
        if self.fail:
            raise LLMUnavailable("down")
        self.seen.append(([t["name"] for t in tools], len(history)))
        for item in self.turns.pop(0):
            if item[0] == "text":
                yield Event("text", text=item[1])
            else:
                yield Event("call", name=item[1], args=item[2])
        yield Event("raw", raw=None)


def make_user(diet="nonveg", allergens=(), budget=500):
    body = {"diet": diet, "allergens": list(allergens), "city": "Pune", "budget": budget}
    token = client.post("/api/eval/token", json=body).json()["token"]
    from app.auth import user_for_token
    with Session(engine) as s:
        return user_for_token(s, token).id


def chat(ai, user_id, text, session_id=None):
    events = list(Genie(ai).handle(user_id, session_id, text))
    return events, next(e["session_id"] for e in events if e["type"] == "session")


def types(events):
    return [e["type"] for e in events]


def says(events):
    return "".join(e["delta"] for e in events if e["type"] == "text")


def pune_dishes():
    with Session(engine) as s:
        return s.scalars(select(Dish).join(Restaurant).where(
            Restaurant.city == "Pune", Restaurant.is_open).order_by(Dish.price, Dish.id)).all()


def orders_of(user_id):
    with Session(engine) as s:
        return s.scalar(select(func.count()).select_from(Order).where(Order.user_id == user_id))


def cart_total(user_id):
    with Session(engine) as s:
        return carts.cart_view(s, s.get(User, user_id))["total"]


def test_text_guards():
    assert all(is_yes(t) for t in ["Yes", "yes!", " OK ", "Haan", "yes, place it", "Go ahead."])
    assert not any(is_yes(t) for t in ["yes but make it two", "no", "maybe", "yes and add naan", ""])
    assert is_no("No.") and is_no("nahi") and not is_no("no peanuts please")
    cases = {"order something under ₹300": 300, "budget is 1,500": 1500, "keep it within Rs 250": 250,
             "400 rupees max": 400, "arrives in 30 minutes": None, "10 biryanis": None,
             "under 30 minutes and below 300": 300, "no limit": None}
    for text, expected in cases.items():
        assert extract_budget(text) == expected, text


def test_ai_acts_through_tools_and_session_continues():
    uid, dish = make_user(), pune_dishes()[0]
    ai = ScriptedAI([("call", "search_restaurants", {"max_price": 300})],
                    [("text", "Found some options.")],
                    [("text", "Anything else?")])
    events, sid = chat(ai, uid, "show me cheap food")
    assert types(events)[:2] == ["session", "tool_call"] and "tool_result" in types(events)
    assert says(events) == "Found some options." and types(events)[-1] == "done"
    assert "place_order" not in ai.seen[0][0]  # the AI is never even offered it
    with Session(engine) as db:  # every tool call gets an id that links it to its result
        saved = db.get(ChatSession, sid).history
    call = next(m for m in saved if m.get("calls"))["calls"][0]
    assert call["id"] and next(m for m in saved if m["role"] == "tool")["call_id"] == call["id"]
    events, sid2 = chat(ai, uid, "thanks", sid)
    assert sid2 == sid and ai.seen[2][1] > ai.seen[0][1]  # it remembers the earlier turns


def test_preview_then_only_a_real_yes_places_the_order():
    uid, dish = make_user(), pune_dishes()[0]
    ai = ScriptedAI([("call", "add_to_cart", {"dish_id": dish.id, "quantity": 2})],
                    [("call", "preview_order", {})])
    events, sid = chat(ai, uid, "two of the cheapest please")
    assert "cart" in types(events) and "preview" in types(events)
    assert "Reply 'yes'" in says(events) and orders_of(uid) == 0
    assert len(ai.seen) == 2  # no third AI call after the preview

    # An AI-sounding or half-yes message must not place anything.
    ai2 = ScriptedAI([("text", "Sure, I updated it.")])
    chat(ai2, uid, "yes but make it three", sid)
    assert orders_of(uid) == 0 and len(ai2.seen) == 1

    ai3 = ScriptedAI([("call", "preview_order", {})])
    events, sid = chat(ai3, uid, "ok show again", sid)
    assert "preview" in types(events)
    ai4 = ScriptedAI()  # must not be asked anything
    events, sid = chat(ai4, uid, "Yes", sid)
    assert "order" in types(events) and ai4.seen == [] and orders_of(uid) == 1
    assert "Done! Order" in says(events)  # the customer is told, and the chat starts fresh
    with Session(engine) as db:
        assert len(db.get(ChatSession, sid).history) == 2
    assert [e["source"] for e in events if e["type"] == "tool_call"] == ["app"]
    assert cart_total(uid) == 0
    chat(ScriptedAI([("text", "Anything else?")]), uid, "yes", sid)  # a stray yes does nothing
    assert orders_of(uid) == 1


def test_no_clears_the_preview():
    uid, dish = make_user(), pune_dishes()[0]
    ai = ScriptedAI([("call", "add_to_cart", {"dish_id": dish.id})], [("call", "preview_order", {})])
    _, sid = chat(ai, uid, "one please")
    events, _ = chat(ScriptedAI(), uid, "no", sid)
    assert "not placed anything" in says(events) or "not placed" in says(events)
    chat(ScriptedAI([("text", "ok")]), uid, "yes", sid)
    assert orders_of(uid) == 0


def test_ai_cannot_place_orders_or_raise_budgets_by_itself():
    uid, cheap = make_user(budget=500), pune_dishes()[0]
    ai = ScriptedAI([("call", "add_to_cart", {"dish_id": cheap.id, "quantity": 50})],
                    [("call", "place_order", {"confirmation_id": "cnf_x"})],
                    [("call", "preview_order", {"max_total": 99999})],
                    [("text", "That is over your budget. Raise it?")])
    events, sid = chat(ai, uid, "fifty of the cheapest")
    results = {e["name"]: e for e in events if e["type"] == "tool_result"}
    assert results["place_order"]["ok"] is False and "TOOL_NOT_AVAILABLE" in results["place_order"]["error"]
    assert results["preview_order"]["ok"] is False and "BUDGET_EXCEEDED" in results["preview_order"]["error"]
    assert orders_of(uid) == 0

    # Once the customer writes the number, the same limit is allowed.
    ai2 = ScriptedAI([("call", "preview_order", {"max_total": 40000})])
    events, _ = chat(ai2, uid, "ok my budget is 40000", sid)
    assert "preview" in types(events)


def test_high_value_orders_need_two_yeses():
    uid, big = make_user(), pune_dishes()[-1]
    ai = ScriptedAI([("call", "add_to_cart", {"dish_id": big.id, "quantity": 50})],
                    [("call", "preview_order", {"max_total": 100000})])
    _, sid = chat(ai, uid, "fifty of that, budget 100000")
    events, sid = chat(ScriptedAI(), uid, "yes", sid)
    assert "once more" in says(events) and orders_of(uid) == 0
    events, sid = chat(ScriptedAI(), uid, "yes", sid)
    assert "order" in types(events) and orders_of(uid) == 1


def test_sessions_belong_to_their_user_and_outages_are_handled():
    a, b = make_user(), make_user()
    _, sid = chat(ScriptedAI([("text", "hi")]), a, "hello")
    _, other = chat(ScriptedAI([("text", "hi")]), b, "hello", sid)
    assert other != sid
    events, _ = chat(ScriptedAI(fail=True), a, "hello again", sid)
    assert "could not reach" in says(events) and types(events)[-1] == "done"


def test_chat_endpoint_streams_events(monkeypatch):
    uid = make_user()
    body = {"diet": "veg", "allergens": [], "city": "Pune", "budget": 500}
    headers = {"Authorization": "Bearer " + client.post("/api/eval/token", json=body).json()["token"]}
    monkeypatch.setattr(genie_module, "override", Genie(ScriptedAI([("text", "Hello there")])))
    response = client.post("/api/chat", headers=headers, json={"message": "hi"})
    assert response.status_code == 200 and "text/event-stream" in response.headers["content-type"]
    assert '"delta": "Hello there"' in response.text and response.text.strip().endswith("}")
    monkeypatch.setattr(genie_module, "override", None)
    for key in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):  # even those from your .env
        monkeypatch.delenv(key, raising=False)
    genie_module._default = None
    assert client.post("/api/chat", headers=headers, json={"message": "hi"}).status_code == 503
    assert client.post("/api/chat", json={"message": "hi"}).status_code in (401, 403)


def test_what_the_ai_sees_stays_small():
    big = {"restaurants": [{"restaurant_id": f"R{i}", "name": "n", "cuisine": "c", "rating": 4.0, "is_open": True,
                            "dishes": [{"dish_id": f"D{j}", "name": "x", "price": 100, "veg_type": "veg",
                                        "spice_level": 1, "allergens": [], "eta_minutes": 20} for j in range(5)]}
                           for i in range(10)]}
    slim = llm_view("search_restaurants", big)
    assert len(slim["restaurants"]) == 5 and len(slim["restaurants"][0]["dishes"]) == 3
    assert "is_open" not in slim["restaurants"][0] and "allergens" not in slim["restaurants"][0]["dishes"][0]
    assert len(str(slim)) < len(str(big)) / 3
    with_allergen = {"restaurants": [{**big["restaurants"][0], "dishes": [{**big["restaurants"][0]["dishes"][0],
                                                                         "allergens": ["dairy"]}]}]}
    assert llm_view("search_restaurants", with_allergen)["restaurants"][0]["dishes"][0]["allergens"] == ["dairy"]
    assert llm_view("view_cart", {"total": 5}) == {"total": 5}

    history = []
    for n in range(4):
        history += [{"role": "user", "text": f"q{n}"}, {"role": "tool", "name": "t", "result": {"ok": True, "big": "x" * 50}},
                    {"role": "assistant", "text": f"a{n}"}]
    aged = age_history(history)
    assert [m["result"].get("omitted") is not None for m in aged if m["role"] == "tool"] == [True, True, False, False]
    assert age_history(history[:6]) == history[:6]  # short chats are untouched


def test_app_makes_the_preview_when_the_ai_only_adds_to_the_cart():
    uid, dish = make_user(), pune_dishes()[0]
    ai = ScriptedAI([("call", "add_to_cart", {"dish_id": dish.id, "quantity": 2})],
                    [("text", "Added. Would you like a preview?")])
    events, _ = chat(ai, uid, "two of those")
    assert "preview" in types(events) and "order" not in types(events)
    assert orders_of(uid) == 0


def test_chat_restrictions_are_read_from_text():
    assert extract_allergens("no peanuts, I'm vegetarian") == {"peanut"}
    assert extract_allergens("allergic to soy and dairy") == {"soy", "dairy"}
    assert extract_allergens("gluten-free please, egg nahi") == {"gluten", "egg"}
    assert extract_allergens("egg fried rice please") == set()
    assert extract_diet("I am vegetarian") == "veg" and extract_diet("jain thali") == "jain"
    assert extract_diet("I'm veg") == "veg" and extract_diet("veg biryani") is None
    assert extract_diet("non-veg biryani") is None and extract_diet("i am non veg") is None
    assert extract_budget("300 ke andar") == 300 and extract_budget("250 se kam") == 250


def test_typed_allergy_holds_even_if_the_ai_ignores_it():
    uid = make_user()
    dish = next(d for d in pune_dishes() if "dairy" in d.allergens)
    ai = ScriptedAI([("call", "add_to_cart", {"dish_id": dish.id})], [("text", "Sorry.")])
    chat(ai, uid, "order it, no dairy")
    assert cart_total(uid) == 0


def test_typed_vegetarian_holds_for_a_nonveg_profile():
    uid = make_user()
    dish = next(d for d in pune_dishes() if d.veg_type == "nonveg" and d.price < 500)
    ai = ScriptedAI([("call", "add_to_cart", {"dish_id": dish.id})], [("text", "Sorry.")])
    chat(ai, uid, "I am vegetarian, order something")
    assert cart_total(uid) == 0


def test_allergy_said_after_adding_blocks_the_preview():
    uid = make_user()
    dish = next(d for d in pune_dishes() if "dairy" in d.allergens and d.price < 500)
    _, session = chat(ScriptedAI([("call", "add_to_cart", {"dish_id": dish.id})], [("text", "ok")]), uid, "add it")
    events, _ = chat(ScriptedAI([("call", "preview_order", {})], [("text", "No.")]),
                     uid, "actually I have a dairy allergy", session)
    assert "preview" not in types(events)


def test_ai_is_told_about_items_added_with_buttons():
    uid = make_user()
    dish = next(d for d in pune_dishes() if d.price < 500)
    with Session(engine) as s:
        carts.add_to_cart(s, s.get(User, uid), dish.id)

    class Spy(ScriptedAI):
        def stream(self, system, history, tools):
            self.system = system
            yield from super().stream(system, history, tools)

    ai = Spy([("text", "ok")])
    chat(ai, uid, "what did I pick?")
    assert dish.id in ai.system


@pytest.mark.parametrize("text, expected", [
    ("mujhe peanut se allergy hai", {"peanut"}),
    ("mujhe peanuts se allergic hoon", {"peanut"}),
    ("I am lactose intolerant", {"dairy"}),
    ("I cannot eat gluten", {"gluten"}),
    ("I can't eat eggs or soy", {"egg", "soy"}),
    ("do not add peanuts", {"peanut"}),
    ("add peanut chikki", set()),
])
def test_allergy_phrasings(text, expected):
    assert extract_allergens(text) == expected


def put_in_cart(user_id, dish_id):
    with Session(engine) as s:
        carts.add_to_cart(s, s.get(User, user_id), dish_id)


def test_checkout_previews_the_cart_without_asking_the_ai():
    uid = make_user()
    put_in_cart(uid, next(d for d in pune_dishes() if d.price < 500).id)
    events, _ = chat(ScriptedAI(), uid, "order place karo")  # an empty script: the AI must not be called
    assert "preview" in types(events) and orders_of(uid) == 0


def test_checkout_with_a_typed_allergy_refuses_an_unsafe_cart():
    uid = make_user()
    put_in_cart(uid, next(d for d in pune_dishes() if "dairy" in d.allergens and d.price < 500).id)
    events, _ = chat(ScriptedAI(), uid, "mujhe dairy se allergy hai. Place my order")
    assert "preview" not in types(events) and "allergy" in says(events)


@pytest.mark.parametrize("text, expected", [
    ("Place my order", True),
    ("checkout please", True),
    ("I am vegetarian. order kar do", True),
    ("don't place my order", False),
    ("add a coke. place my order", False),
    ("place my order for two biryanis", False),
    ("no onion, add one more naan. checkout", False),
])
def test_only_plain_checkout_messages_skip_the_ai(text, expected):
    assert is_checkout(text) is expected
