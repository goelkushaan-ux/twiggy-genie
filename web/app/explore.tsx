"use client";
import { useEffect, useState } from "react";
import { call } from "./api";

const FAVES = "twiggy-favourites"; // saved in this browser only

function savedFaves(): string[] {
  try { return JSON.parse(localStorage.getItem(FAVES) ?? "[]"); } catch { return []; }
}

// The dataset has no photos, so each banner uses the cuisine name instead of a made-up picture.
export function Explore({ token, onCart, onlyFaves }: { token: string; onCart: () => void; onlyFaves: boolean }) {
  const [list, setList] = useState<any[] | null>(null);
  const [open, setOpen] = useState<any>(null); // the restaurant whose full menu is showing
  const [faves, setFaves] = useState<string[]>(savedFaves);
  const [query, setQuery] = useState("");
  const [note, setNote] = useState("");

  const get = async (path: string) => (await call(path, token)).json();
  const fail = (err: any) => setNote(err.message);

  async function search() {
    setList(null); setOpen(null); setNote("");
    try { setList(await get("/api/restaurants" + (query ? `?query=${encodeURIComponent(query)}` : ""))); }
    catch (err: any) { setList([]); fail(err); }
  }
  // Favourites are loaded one by one, so they show even if a search would not list them.
  async function loadFaves() {
    setList(null); setOpen(null); setNote("");
    const found = await Promise.all(savedFaves().map(id => get(`/api/restaurants/${id}/menu`).catch(() => null)));
    setList(found.filter(Boolean));
  }
  useEffect(() => { if (onlyFaves) loadFaves(); else search(); }, [onlyFaves]);

  function toggle(id: string) {
    const next = faves.includes(id) ? faves.filter(f => f !== id) : [...faves, id];
    setFaves(next);
    try { localStorage.setItem(FAVES, JSON.stringify(next)); } catch { /* storage blocked */ }
  }
  async function add(dish: any) {
    try {
      await call("/api/cart/items", token, { dish_id: dish.dish_id, quantity: 1 });
      setNote(`Added ${dish.name} to your cart.`); onCart();
    } catch (err: any) { fail(err); }
  }
  const banner = (r: any) => <div className="banner"><span>{r.cuisine}</span></div>;

  if (open) return <div className="page">
    <button className="ghost" onClick={() => setOpen(null)}>Back to restaurants</button>
    {banner(open)}
    <div className="row">
      <h2 className="name">{open.name}</h2>
      <button className="ghost" aria-pressed={faves.includes(open.restaurant_id)} onClick={() => toggle(open.restaurant_id)}>
        {faves.includes(open.restaurant_id) ? "♥ Saved" : "♡ Save"}</button>
    </div>
    <p className="muted">Rated {open.rating}. You see only dishes that fit your diet and allergies.</p>
    <p role="status">{note}</p>
    <div className="dishes">
      {open.dishes.map((d: any) => <article key={d.dish_id} className="dish">
        <span className={`mark ${d.veg_type}`} role="img" aria-label={d.veg_type} />
        <b>{d.name}</b>
        <span className="muted">₹{d.price}, about {d.eta_minutes} min</span>
        <button className="ghost" onClick={() => add(d)}>Add</button>
      </article>)}
    </div>
  </div>;

  return <div className="page">
    {onlyFaves ? <h2>Favourites</h2> :
      <form className="bar" onSubmit={e => { e.preventDefault(); search(); }}>
        <input value={query} onChange={e => setQuery(e.target.value)} placeholder="Dish, cuisine or restaurant" />
        <button>Search</button>
      </form>}
    <p role="status">{note}</p>
    {!list && <p className="muted">Loading restaurants…</p>}
    {list?.length === 0 && <p className="muted">{onlyFaves ? "Open a restaurant and press Save to keep it here." : "No open restaurants match."}</p>}
    <div className="cards">
      {list?.map(r => <button key={r.restaurant_id} className="card"
        onClick={() => get(`/api/restaurants/${r.restaurant_id}/menu`).then(setOpen).catch(fail)}>
        {banner(r)}<b>{r.name}</b><span className="muted">Rated {r.rating}</span>
      </button>)}
    </div>
  </div>;
}
