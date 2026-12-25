"use client";
import { useEffect, useState } from "react";
import { call } from "./api";

// Browse restaurants without the AI. The server returns only dishes safe for this customer.
export function Explore({ token, onCart }: { token: string; onCart: () => void }) {
  const [list, setList] = useState<any[] | null>(null);
  const [query, setQuery] = useState("");
  const [note, setNote] = useState("");

  async function load() {
    setList(null);
    try {
      const path = "/api/restaurants" + (query ? `?query=${encodeURIComponent(query)}` : "");
      setList(await (await call(path, token)).json());
    } catch (err: any) { setList([]); setNote(err.message); }
  }
  useEffect(() => { load(); }, []);

  async function add(dish: any) {
    try {
      await call("/api/cart/items", token, { dish_id: dish.dish_id, quantity: 1 });
      setNote(`Added ${dish.name}.`);
      onCart();
    } catch (err: any) { setNote(err.message); }
  }

  return <div className="page">
    <form className="bar" onSubmit={e => { e.preventDefault(); setNote(""); load(); }}>
      <input value={query} onChange={e => setQuery(e.target.value)} placeholder="Dish, cuisine or restaurant" />
      <button>Search</button>
    </form>
    <p role="status">{note}</p>
    {!list && <p className="muted">Loading restaurants…</p>}
    {list?.length === 0 && <p className="muted">No open restaurants match. Try another search.</p>}
    {list?.map(r => <section key={r.restaurant_id} className="restaurant">
      <h2>{r.name}</h2>
      <p className="muted">{r.cuisine}, rated {r.rating}</p>
      <div className="dishes">
        {r.dishes.map((d: any) => <article key={d.dish_id} className="dish">
          <span className={`mark ${d.veg_type}`} role="img" aria-label={d.veg_type} />
          <b>{d.name}</b>
          <span className="muted">₹{d.price}, about {d.eta_minutes} min</span>
          <button className="ghost" onClick={() => add(d)}>Add to cart</button>
        </article>)}
      </div>
    </section>)}
  </div>;
}
