
"use client";

import { useEffect, useState, type FormEvent } from "react";
import { call, readEvents } from "./api";
import { Orders, Profile } from "./panels";

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Pune", "Chennai"];
const DIETS = ["veg", "jain", "eggetarian", "nonveg"];

type Line = {
  who: "you" | "genie" | "tool" | "error";
  text: string;
};

// The AI marks names as **bold**. Show that as real bold text.
const bold = (text: string) =>
  text.split(/\*\*(.+?)\*\*/g).map((part, i) =>
    i % 2 ? <b key={i}>{part}</b> : part
  );

const STEP: Record<string, string> = {
  search_restaurants: "Searched restaurants",
  get_menu: "Read the menu",
  add_to_cart: "Added to cart",
  update_cart_item: "Changed the cart",
  clear_cart: "Emptied the cart",
  view_cart: "Checked the cart",
  preview_order: "Prepared your preview",
  place_order: "Placed the order",
  track_order: "Checked the order",
  cancel_order: "Cancelled the order",
};

const IDEAS: Record<string, string[]> = {
  veg: ["Something spicy under ₹300", "A veg dinner under ₹350", "A dessert under ₹150"],
  jain: ["A light Jain lunch", "Jain snacks", "A dessert under ₹150"],
  eggetarian: ["Egg fried rice", "Something spicy under ₹300", "A dessert under ₹150"],
  nonveg: ["Chicken biryani for two", "Something spicy under ₹300", "A dessert under ₹150"],
};

export default function Page() {
  const [token, setToken] = useState<string | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    setToken(localStorage.getItem("token"));
    setReady(true);
  }, []);

  const save = (t: string | null) => {
    if (t) localStorage.setItem("token", t);
    else localStorage.removeItem("token");
    setToken(t);
  };

  if (!ready) return null;

  return token
    ? <Chat token={token} logout={() => save(null)} />
    : <Auth onToken={save} />;
}

function Auth({ onToken }: { onToken: (t: string) => void }) {
  const [signup, setSignup] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();

    const f: Record<string, any> = Object.fromEntries(
      new FormData(e.currentTarget)
    );

    if (signup) {
      f.budget = Number(f.budget);
      f.allergens = f.allergens
        .split(",")
        .map((a: string) => a.trim())
        .filter(Boolean);
    }

    setBusy(true);
    setError("");

    try {
      const res = await call(
        signup ? "/api/auth/signup" : "/api/auth/login",
        null,
        f
      );

      onToken((await res.json()).token);
    } catch (err: any) {
      setError(err.message);
    }

    setBusy(false);
  }

  return (
    <form className="auth" onSubmit={submit}>
      <h1>🍽️ Twiggy Genie</h1>
      <p className="muted">Tell me what you feel like eating.</p>

      <input name="email" type="email" placeholder="Email" required />
      <input
        name="password"
        type="password"
        placeholder="Password"
        minLength={signup ? 8 : 1}
        required
      />

      {signup && <>
        <input name="address" placeholder="Delivery address" minLength={3} required />

        <select name="city">
          {CITIES.map(c => <option key={c}>{c}</option>)}
        </select>

        <select name="diet">
          {DIETS.map(d => <option key={d}>{d}</option>)}
        </select>

        <input name="allergens" placeholder="Allergies, e.g. peanut, dairy" />
        <input name="budget" type="number" min={1} defaultValue={500} required />
      </>}

      {error && <p className="error">{error}</p>}

      <button disabled={busy}>
        {busy ? "Please wait…" : signup ? "Sign up" : "Log in"}
      </button>

      <button
        type="button"
        className="link"
        onClick={() => setSignup(!signup)}
      >
        {signup ? "I have an account" : "Create an account"}
      </button>
    </form>
  );
}

function Chat({ token, logout }: { token: string; logout: () => void }) {
  const [lines, setLines] = useState<Line[]>([]);
  const [cart, setCart] = useState<any>(null);
  const [preview, setPreview] = useState<any>(null);
  const [session, setSession] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [diet, setDiet] = useState("");
  const [chatRestored, setChatRestored] = useState(false);

  const storageKey = `twiggy-chat:${token}`;

  const add = (who: Line["who"], text: string) => {
    setLines(l => [...l, { who, text }]);
  };

  // Restore chat, session and pending preview after refresh.
  useEffect(() => {
    try {
      const saved = localStorage.getItem(storageKey);

      if (saved) {
        const parsed = JSON.parse(saved);

        if (Array.isArray(parsed.lines)) {
          setLines(
            parsed.lines.filter((line: any) =>
              line &&
              ["you", "genie", "tool", "error"].includes(line.who) &&
              typeof line.text === "string"
            ).slice(-100)
          );
        }

        if (
          typeof parsed.session_id === "string" &&
          parsed.session_id
        ) {
          setSession(parsed.session_id);
        }

        if (parsed.preview && typeof parsed.preview === "object") {
          setPreview(parsed.preview);
        }
      }
    } catch {
      localStorage.removeItem(storageKey);
    } finally {
      setChatRestored(true);
    }
  }, [storageKey]);

  // Save chat whenever messages, session or preview changes.
  useEffect(() => {
    if (!chatRestored) return;

    try {
      localStorage.setItem(
        storageKey,
        JSON.stringify({
          session_id: session,
          lines: lines.slice(-100),
          preview,
        })
      );
    } catch {
      // Chat should continue even if browser storage is unavailable.
    }
  }, [chatRestored, storageKey, session, lines, preview]);

  async function loadCart() {
    try {
      setCart(await (await call("/api/cart", token)).json());
    } catch (err: any) {
      if (err.status === 401) logout();
    }
  }

  async function loadDiet() {
    try {
      setDiet((await (await call("/api/profile", token)).json()).diet);
    } catch {
      // Suggestions remain hidden if profile cannot be loaded.
    }
  }

  useEffect(() => {
    loadCart();
    loadDiet();
  }, []);

  function onEvent(e: any) {
    if (e.type === "session") {
      setSession(e.session_id);
    } else if (e.type === "text") {
      setLines(l =>
        l.at(-1)?.who === "genie"
          ? [
              ...l.slice(0, -1),
              { who: "genie", text: l.at(-1)!.text + e.delta },
            ]
          : [...l, { who: "genie", text: e.delta }]
      );
    } else if (e.type === "tool_call") {
      const args = Object.fromEntries(
        Object.entries(e.args ?? {}).filter(([k, v]) =>
          k !== "confirmation_id" &&
          v !== null &&
          !(Array.isArray(v) && !v.length)
        )
      );

      add(
        "tool",
        `${STEP[e.name] ?? e.name}|${e.name} ${JSON.stringify(args)}`
      );
    } else if (e.type === "tool_result" && !e.ok) {
      add(
        "tool",
        `A step did not work|${e.name} ${JSON.stringify(e.error ?? "")}`
      );
    } else if (e.type === "cart") {
      setCart(e.cart);
    } else if (e.type === "preview") {
      setPreview(e.preview);
    } else if (e.type === "error") {
      add("error", e.message);
    }
  }

  async function send(message: string) {
    if (!message.trim() || busy || !chatRestored) return;

    add("you", message);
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

      add("error", err.message + " Please try again.");
    }

    await loadCart();
    setBusy(false);
  }

  function newChat() {
    setSession(null);
    setLines([]);
    setPreview(null);
    localStorage.removeItem(storageKey);
  }

  return (
    <main>
      <section className="chat">
        <header>
          <h1>🍽️ Twiggy Genie</h1>

          <span>
            <button
              className="link"
              disabled={busy || !chatRestored}
              onClick={newChat}
            >
              New chat
            </button>

            <button
              className="link"
              onClick={() => setEditing(!editing)}
            >
              {editing ? "Close profile" : "Profile"}
            </button>

            <button className="link" onClick={logout}>
              Log out
            </button>
          </span>
        </header>

        <div className="lines">
          {!chatRestored && (
            <p className="muted">Restoring your chat…</p>
          )}

          {chatRestored && !lines.length && <>
            <h2>What are you craving? 🍛</h2>

            <div className="chips">
              {(IDEAS[diet] ?? []).map(text => (
                <button
                  key={text}
                  disabled={busy || !chatRestored}
                  onClick={() => send(text)}
                >
                  {text}
                </button>
              ))}
            </div>
          </>}

          {lines.map((l, i) =>
            l.who === "tool" ? (
              <details key={i} className="tool">
                <summary>{l.text.split("|")[0]}</summary>
                {l.text.slice(l.text.indexOf("|") + 1)}
              </details>
            ) : (
              <div key={i} className={l.who}>
                {bold(l.text)}
              </div>
            )
          )}

          {busy && <p className="muted">Genie is working…</p>}

          {preview && (
            <div className="preview">
              <b>{preview.restaurant_name}</b>

              {preview.items.map((i: any) => (
                <div key={i.dish_id}>
                  {i.quantity} × {i.name}: ₹{i.line_total}
                </div>
              ))}

              <b>
                Total ₹{preview.total} · about {preview.eta_minutes} min
              </b>

              <div>Deliver to: {preview.address}</div>

              <button
                disabled={busy || !chatRestored}
                onClick={() => send("yes")}
              >
                Yes, place order
              </button>

              <button
                disabled={busy || !chatRestored}
                className="link"
                onClick={() => send("no")}
              >
                No
              </button>
            </div>
          )}
        </div>

        <form
          onSubmit={e => {
            e.preventDefault();
            send(input);
          }}
        >
          <input
            value={input}
            onChange={e => setInput(e.target.value)}
            placeholder="What would you like?"
            maxLength={2000}
            disabled={!chatRestored || busy}
          />

          <button disabled={!chatRestored || busy}>
            Send
          </button>
        </form>
      </section>

      <aside>
        {editing && (
          <Profile
            token={token}
            onSaved={() => {
              setPreview(null);
              loadCart();
              loadDiet();
            }}
          />
        )}

        <h2>🛒 Cart</h2>

        {!cart?.items?.length ? (
          <p className="muted">Your cart is empty.</p>
        ) : <>
          <b>{cart.restaurant_name}</b>

          {cart.items.map((i: any) => (
            <p key={i.dish_id}>
              {i.quantity} × {i.name}
              <br />
              ₹{i.unit_price} each · ₹{i.line_total}
            </p>
          ))}

          <p>Delivery ₹{cart.delivery_fee}</p>
          <b>Total ₹{cart.total}</b>

          {cart.over_budget && (
            <p className="error">
              Above your ₹{cart.budget} budget
            </p>
          )}
        </>}

        <Orders token={token} refresh={busy} />
      </aside>
    </main>
  );
}
