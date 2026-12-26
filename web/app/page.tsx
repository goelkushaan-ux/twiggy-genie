
"use client";

import { ForNow } from "./fornow";
import { Voice } from "./voice";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { call, readEvents, API } from "./api";
import { Orders, Profile } from "./panels";
import { Explore } from "./explore";
import { Cart } from "./cart";

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Pune", "Chennai"];
const DIETS = ["veg", "jain", "eggetarian", "nonveg"];
const CHAT_KEY = "twiggy-chat";

type Line = {
  who: "you" | "genie" | "error" | "update";
  text: string;
};

type ToolStep = {
  id: number;
  name: string;
  label: string;
  args: Record<string, unknown>;
  status: "running" | "success" | "error";
  detail?: string;
};

const STEP: Record<string, string> = {
  search_restaurants: "Searching restaurants",
  get_menu: "Checking the menu",
  add_to_cart: "Adding item to cart",
  update_cart_item: "Updating your cart",
  clear_cart: "Clearing your cart",
  view_cart: "Checking your cart",
  preview_order: "Preparing order preview",
  place_order: "Placing your order",
  track_order: "Tracking your order",
  cancel_order: "Cancelling your order",
};

const IDEAS: Record<string, string[]> = {
  veg: [
    "Something spicy under ₹300",
    "A veg dinner under ₹350",
    "Suggest a dessert under ₹150",
  ],
  jain: [
    "A light Jain lunch",
    "Jain snacks",
    "A dessert under ₹150",
  ],
  eggetarian: [
    "Egg fried rice",
    "Something spicy under ₹300",
    "A dessert under ₹150",
  ],
  nonveg: [
    "Chicken biryani for two",
    "Something spicy under ₹300",
    "A dessert under ₹150",
  ],
};

function renderBold(text: string) {
  return text.split(/\*\*(.+?)\*\*/g).map((part, i) =>
    i % 2 ? <strong key={i}>{part}</strong> : part
  );
}

function formatToolArgs(args: Record<string, unknown>) {
  return Object.entries(args)
    .filter(([key, value]) =>
      key !== "confirmation_id" &&
      value !== null &&
      !(Array.isArray(value) && value.length === 0)
    )
    .map(([key, value]) => `${key}: ${JSON.stringify(value)}`)
    .join(" · ");
}

export default function Page() {
  const [token, setToken] = useState<string | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    setToken(localStorage.getItem("token"));
    setReady(true);
  }, []);

  const save = (newToken: string | null) => {
    localStorage.removeItem(CHAT_KEY);

    if (newToken) {
      localStorage.setItem("token", newToken);
    } else {
      localStorage.removeItem("token");
    }

    setToken(newToken);
  };

  if (!ready) return null;

  const logout = async () => {
    try {
      await call("/api/auth/logout", token, undefined, "POST");
    } catch {
      // Clear the local session even if the server is unavailable.
    }
    save(null);
  };

  return token
    ? <Chat token={token} logout={logout} />
    : <Auth onToken={save} />;
}

function Auth({ onToken }: { onToken: (token: string) => void }) {
  const [signup, setSignup] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();

    const form = e.currentTarget;
    const data: Record<string, any> = Object.fromEntries(
      new FormData(form)
    );

    if (signup) {
      data.budget = Number(data.budget);
      data.allergens = data.allergens
        .split(",")
        .map((a: string) => a.trim())
        .filter(Boolean);
    }

    setBusy(true);
    setError("");

    try {
      const response = await call(
        signup ? "/api/auth/signup" : "/api/auth/login",
        null,
        data
      );

      onToken((await response.json()).token);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="auth" onSubmit={submit}>
      <div className="auth-brand">🍃 Twiggy Genie</div>
      <h1>{signup ? "Create your account" : "Welcome back"}</h1>
      <p className="muted">
        {signup
          ? "A little about you helps Genie find the right food."
          : "Your next favourite meal is just a conversation away."}
      </p>

      <input name="email" type="email" placeholder="Email" required />
      <input
        name="password"
        type="password"
        placeholder="Password"
        minLength={signup ? 8 : 1}
        required
      />

      {signup && (
        <>
          <input
            name="address"
            placeholder="Delivery address"
            minLength={3}
            required
          />
          <select name="city">
            {CITIES.map(city => <option key={city}>{city}</option>)}
          </select>
          <select name="diet">
            {DIETS.map(diet => <option key={diet}>{diet}</option>)}
          </select>
          <input
            name="allergens"
            placeholder="Allergies, e.g. peanut, dairy"
          />
          <input
            name="budget"
            type="number"
            min={1}
            defaultValue={500}
            required
          />
        </>
      )}

      {error && <p className="error" role="alert">{error}</p>}

      <button disabled={busy}>
        {busy ? "Please wait…" : signup ? "Create account" : "Log in"}
      </button>

      <button
        type="button"
        className="link"
        onClick={() => {
          setSignup(!signup);
          setError("");
        }}
      >
        {signup ? "Already have an account? Log in" : "New here? Create an account"}
      </button>
    </form>
  );
}

function Chat({
  token,
  logout,
}: {
  token: string;
  logout: () => void;
}) {
  const [lines, setLines] = useState<Line[]>([]);
  const [tools, setTools] = useState<ToolStep[]>([]);
  const [cart, setCart] = useState<any>(null);
  const [preview, setPreview] = useState<any>(null);
  const [session, setSession] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [view, setView] = useState("explore");
  const [diet, setDiet] = useState("");
  const [restored, setRestored] = useState(false);

  // Structured restaurant and menu results from Genie.
  const [restaurantResults, setRestaurantResults] = useState<any[]>([]);

  const toolCounter = useRef(0);

  useEffect(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(CHAT_KEY) ?? "null");

      if (saved) {
        setLines(saved.lines ?? []);
        setSession(saved.session ?? null);
        setTools(saved.tools ?? []);
        toolCounter.current = Math.max(
          0,
          ...(saved.tools ?? []).map((t: ToolStep) => t.id)
        );

        if (
          saved.preview &&
          Date.parse(saved.preview.expires_at) > Date.now()
        ) {
          setPreview(saved.preview);
        }
      }
    } catch {
      // Start with a clean conversation if saved data is invalid.
    }

    setRestored(true);
  }, []);

  useEffect(() => {
    if (!restored) return;

    try {
      localStorage.setItem(
        CHAT_KEY,
        JSON.stringify({
          session,
          preview,
          lines: lines.slice(-100),
          tools: tools.slice(-40),
        })
      );
    } catch {
      // Chat continues to work even if browser storage is unavailable.
    }
  }, [restored, session, preview, lines, tools]);

  // Live order tracking: the server pushes statuses and each change is posted in the chat.
  const seen = useRef<Record<string, string>>({});
  useEffect(() => {
    const stop = new AbortController();
    (async () => {
      while (!stop.signal.aborted) {
        try {
          const res = await fetch(API + "/api/orders/stream", {
            headers: { Authorization: `Bearer ${token}` }, signal: stop.signal,
          });
          if (res.status === 401) return;
          if (res.ok) await readEvents(res, (list: any[]) => {
            for (const o of list) {
              const before = seen.current[o.order_id];
              seen.current[o.order_id] = o.status;
              if (before && before !== o.status) {
                const text = `📦 Order ${o.order_id} from ${o.restaurant_name} is now ${o.status.replaceAll("_", " ").toLowerCase()}.`;
                setLines(current => [...current, { who: "update", text }]);
              }
            }
          });
        } catch { /* offline or closed: try again below */ }
        await new Promise(done => setTimeout(done, 5000));
      }
    })();
    return () => stop.abort();
  }, [token]);

  const addLine = (who: Line["who"], text: string) => {
    setLines(current => [...current, { who, text }]);
  };

  async function loadCart() {
    try {
      setCart(await (await call("/api/cart", token)).json());
    } catch (err: any) {
      if (err.status === 401) logout();
    }
  }

  async function loadDiet() {
    try {
      const profile = await (await call("/api/profile", token)).json();
      setDiet(profile.diet);
    } catch {
      // Suggestions are optional.
    }
  }

  useEffect(() => {
    loadCart();
    loadDiet();
  }, []);

  function onEvent(event: any) {
    // Once there is an order preview, the search cards have done their job.
    if (event.type === "preview") setRestaurantResults([]);
    if (event.type === "session") {
      setSession(event.session_id);
      return;
    }

    if (event.type === "text") {
      setLines(current => {
        const last = current[current.length - 1];

        if (last?.who === "genie") {
          return [
            ...current.slice(0, -1),
            { who: "genie", text: last.text + event.delta },
          ];
        }

        return [...current, { who: "genie", text: event.delta }];
      });
      return;
    }

    if (event.type === "tool_call") {
      const args = Object.fromEntries(
        Object.entries(event.args ?? {}).filter(([key, value]) =>
          key !== "confirmation_id" &&
          value !== null &&
          !(Array.isArray(value) && value.length === 0)
        )
      );

      const id = ++toolCounter.current;

      setTools(existing => [
        ...existing,
        {
          id,
          name: event.name,
          label: STEP[event.name] ?? event.name,
          args,
          status: "running",
        },
      ]);
      return;
    }

    if (event.type === "tool_result") {
      setTools(current => {
        const index = [...current]
          .reverse()
          .findIndex(step =>
            step.name === event.name && step.status === "running"
          );

        if (index === -1) return current;

        const actualIndex = current.length - 1 - index;

        return current.map((step, i) =>
          i === actualIndex
            ? {
              ...step,
              status: event.ok ? "success" : "error",
              detail: event.ok
                ? "Completed successfully"
                : typeof event.error === "string"
                  ? event.error
                  : JSON.stringify(event.error ?? "Something went wrong"),
            }
            : step
        );
      });
      return;
    }

    // Restaurant search results.
    if (event.type === "restaurant_results") {
      setRestaurantResults(event.restaurants ?? []);
      return;
    }

    // A requested restaurant menu is merged into the displayed results.
    if (event.type === "restaurant_menu") {
      const restaurant = event.restaurant;

      if (!restaurant) return;

      setRestaurantResults(current => {
        const exists = current.some(
          item => item.restaurant_id === restaurant.restaurant_id
        );

        return exists
          ? current.map(item =>
            item.restaurant_id === restaurant.restaurant_id
              ? restaurant
              : item
          )
          : [...current, restaurant];
      });
      return;
    }

    if (event.type === "cart") {
      setCart(event.cart);
      return;
    }

    if (event.type === "preview") {
      setPreview(event.preview);
      return;
    }

    if (event.type === "error") {
      addLine("error", event.message);
    }
  }

  async function send(message: string) {
    if (!message.trim() || busy) return;

    addLine("you", message);
    setInput("");
    setPreview(null);
    setBusy(true);

    try {
      await readEvents(
        await call("/api/chat", token, {
          message,
          session_id: session,
        }),
        onEvent
      );
    } catch (err: any) {
      if (err.status === 401) {
        logout();
        return;
      }

      addLine("error", err.message + " Please try again.");
    } finally {
      await loadCart();
      setBusy(false);
    }
  }

  // Use Genie for adding items so chat-level diet/allergen rules remain active.
  function addDishToCart(dishName: string) {
    send(`Add ${dishName} to my cart.`);
  }

  function newChat() {
    setSession(null);
    setLines([]);
    setTools([]);
    setPreview(null);
    setRestaurantResults([]);
    toolCounter.current = 0;
  }

  const count =
    cart?.items?.reduce(
      (total: number, item: any) => total + item.quantity,
      0
    ) ?? 0;

  async function emptyCart() {
    try {
      setCart(
        await (await call("/api/cart", token, undefined, "DELETE")).json()
      );
      setPreview(null);
    } catch (err: any) {
      addLine("error", err.message);
    }
  }

  const suggestions = IDEAS[diet] ?? IDEAS.veg;

  return (
    <main data-view={view}>
      <nav className="app-nav">
        <h1 className="brand">Twiggy<span>Genie</span></h1>

        <div className="nav-links">
          {[
            ["explore", "Explore"],
            ["favourites", "Favourites"],
            ["chat", "Genie"],
            ["cart", "Cart"],
            ["orders", "Orders"],
            ["profile", "Profile"],
          ].map(([id, label]) => (
            <button
              key={id}
              className={`tab ${view === id ? "active" : ""}`}
              aria-current={view === id ? "page" : undefined}
              onClick={() => setView(id)}
            >
              {label}
              {id === "cart" && count > 0 ? ` (${count})` : ""}
            </button>
          ))}
        </div>

        <button className="tab logout-tab" onClick={logout}>
          Log out
        </button>
      </nav>

      <section className="centre">
        {(view === "explore" || view === "favourites") && (
          <Explore
            onlyFaves={view === "favourites"}
            token={token}
            onCart={() => {
              setPreview(null);
              loadCart();
            }}
          />
        )}

        {view === "orders" && (
          <div className="page">
            <Orders token={token} refresh={busy} />
          </div>
        )}

        {view === "profile" && (
          <div className="page">
            <Profile
              token={token}
              onSaved={() => {
                setPreview(null);
                loadCart();
                loadDiet();
              }}
            />
          </div>
        )}

        {view === "cart" && (
          <div className="page bill">
            <Cart
              token={token}
              cart={cart}
              onEmpty={emptyCart}
              onChanged={() => {
                setPreview(null);
                loadCart();
              }}
              onPlaced={() => {
                setPreview(null);
                loadCart();
                setView("orders");
              }}
            />
          </div>
        )}
      </section>

      <aside className="chat genie-panel">
        <header className="genie-header">
          <div className="genie-identity">
            <div className="genie-avatar">✦</div>
            <div>
              <h2>Genie Assistant</h2>
              <span className="online-label">
                <span className="online-dot" />
                Your food companion
              </span>
            </div>
          </div>

          <button
            className="new-chat-button"
            disabled={busy}
            onClick={newChat}
            title="Start a new conversation"
          >
            + New chat
          </button>
        </header>

        <div className="lines genie-messages">
          {!lines.length && (
            <div className="genie-welcome">
              <div className="welcome-icon">🍃</div>
              <p className="eyebrow">YOUR PERSONAL FOOD ASSISTANT</p>
              <h2>Hey there! What are you craving?</h2>
              <p className="welcome-description">
                Tell me what you feel like eating. I’ll find restaurants,
                check menus and help you place your order.
              </p>

              <ForNow token={token} busy={busy} onPick={send} />
              <div className="suggestion-heading">TRY ASKING</div>
              <div className="chips suggestion-list">
                {suggestions.map(idea => (
                  <button
                    key={idea}
                    disabled={busy}
                    onClick={() => send(idea)}
                  >
                    {idea}
                    <span>↗</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {lines.map((line, index) => (
            <div key={index} className={`message-row ${line.who}`}>
              {line.who === "genie" && (
                <div className="message-avatar">✦</div>
              )}
              <div className={`message-bubble ${line.who}`}>
                {renderBold(line.text)}
              </div>
            </div>
          ))}

          {/* Restaurant and dish cards */}
          {restaurantResults.length > 0 && (
            <div className="restaurant-results">
              <h3 className="results-heading">🍽️ Restaurants for you</h3>

              {restaurantResults.slice(0, 3).map(restaurant => (
                <div
                  className="restaurant-card"
                  key={restaurant.restaurant_id}
                >
                  <div className="restaurant-card-header">
                    <div>
                      <h3>{restaurant.name}</h3>
                      <p>{restaurant.cuisine}</p>
                    </div>

                    <span className="restaurant-rating">
                      ★ {restaurant.rating ?? "N/A"}
                    </span>
                  </div>

                  <div
                    className={`restaurant-open ${restaurant.is_open ? "open" : "closed"
                      }`}
                  >
                    {restaurant.is_open ? "● Open" : "● Closed"}
                  </div>

                  {(restaurant.dishes ?? []).length > 0 ? (
                    restaurant.dishes.slice(0, 5).map((dish: any) => (
                      <div className="dish-card" key={dish.dish_id}>
                        <div className="dish-info">
                          <div>
                            <strong>{dish.name}</strong>
                            <p className="dish-meta">
                              {dish.veg_type && (
                                <span>{dish.veg_type}</span>
                              )}
                              {dish.spice_level != null && (
                                <span>🌶️ {dish.spice_level}/5</span>
                              )}
                              {dish.eta_minutes != null && (
                                <span>⏱️ {dish.eta_minutes} min</span>
                              )}
                            </p>
                          </div>

                          <b>₹{dish.price}</b>
                        </div>

                        {dish.allergens?.length > 0 && (
                          <p className="dish-allergens">
                            Contains: {dish.allergens.join(", ")}
                          </p>
                        )}

                        <button
                          disabled={!restaurant.is_open || busy}
                          onClick={() => addDishToCart(dish.name)}
                        >
                          ＋ Add to cart
                        </button>
                      </div>
                    ))
                  ) : (
                    <p className="no-dishes">
                      No dishes available to display.
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}

          {tools.length > 0 && (
            <div className="tool-timeline">
              <div className="timeline-heading">
                <span>⚙</span>
                Genie activity
                <span className="timeline-count">{tools.length} steps</span>
              </div>

              {tools.slice(-8).map(step => (
                <details className="timeline-step" key={step.id}>
                  <summary>
                    <span className={`step-indicator ${step.status}`}>
                      {step.status === "success"
                        ? "✓"
                        : step.status === "error"
                          ? "!"
                          : "·"}
                    </span>

                    <span className="step-label">{step.label}</span>

                    <span className={`step-status ${step.status}`}>
                      {step.status === "running"
                        ? "Running"
                        : step.status === "success"
                          ? "Done"
                          : "Failed"}
                    </span>
                  </summary>

                  <div className="step-details">
                    <code>{step.name}</code>
                    {Object.keys(step.args).length > 0 && (
                      <p>{formatToolArgs(step.args)}</p>
                    )}
                    {step.detail && <p>{step.detail}</p>}
                  </div>
                </details>
              ))}
            </div>
          )}

          {busy && (
            <div className="message-row genie">
              <div className="message-avatar">✦</div>
              <div className="typing-bubble">
                <span />
                <span />
                <span />
              </div>
            </div>
          )}

          {preview && (
            <div className="order-preview-card">
              <div className="preview-topline">
                <span>ORDER SUMMARY</span>
                <span className="preview-ready">Ready to confirm</span>
              </div>

              <h3>{preview.restaurant_name}</h3>
              <p className="preview-subtitle">
                Review everything before placing your order.
              </p>

              <div className="preview-items">
                {(preview.items ?? []).map((item: any) => (
                  <div className="preview-item" key={item.dish_id}>
                    <span>
                      <b>{item.quantity} ×</b> {item.name}
                    </span>
                    <strong>₹{item.line_total}</strong>
                  </div>
                ))}
              </div>

              <div className="preview-total">
                <span>Total amount</span>
                <strong>₹{preview.total}</strong>
              </div>

              <div className="preview-meta">
                <div>
                  <span>DELIVERY ADDRESS</span>
                  <b>{preview.address}</b>
                </div>
                <div>
                  <span>ESTIMATED DELIVERY</span>
                  <b>{preview.eta_minutes} min</b>
                </div>
              </div>

              <p className="preview-confirm-note">
                Your order will only be placed after your confirmation.
              </p>

              <button
                className="confirm-order-button"
                disabled={busy}
                onClick={() => send("yes")}
              >
                Yes, place my order · ₹{preview.total}
              </button>

              <button
                className="decline-order-button"
                disabled={busy}
                onClick={() => send("no")}
              >
                No, don't place it
              </button>
            </div>
          )}

          <div className="message-end" />
        </div>

        <form
          className="genie-composer"
          onSubmit={e => {
            e.preventDefault();
            send(input);
          }}
        >
          <Voice
            text={input}
            busy={busy}
            onText={setInput}
            reply={[...lines].reverse().find(l => l.who === "genie")?.text ?? ""}
          />
          <input
            value={input}
            onChange={e => setInput(e.target.value)}
            placeholder="Ask Genie anything about food..."
            maxLength={2000}
            disabled={busy}
          />
          <button disabled={busy || !input.trim()} aria-label="Send message">
            ↑
          </button>
        </form>

        <p className="composer-footnote">
          Genie can make mistakes. Review your order before confirming.
        </p>
      </aside>
    </main>
  );
}
