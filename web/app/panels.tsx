"use client";
import { useEffect, useState, type FormEvent } from "react";
import { call } from "./api";

const STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];
const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Pune", "Chennai"];

// The customer's latest orders. The server works out the status, so we just ask again every 10s.
export function Orders({ token, refresh }: { token: string; refresh: boolean }) {
  const [orders, setOrders] = useState<any[]>([]);
  const [error, setError] = useState("");

  async function load() {
    try { setOrders(await (await call("/api/orders", token)).json()); } catch { /* next poll retries */ }
  }
  useEffect(() => {
    load();
    const timer = setInterval(load, 10_000);
    return () => clearInterval(timer);
  }, [refresh]);

  async function cancel(id: string) {
    setError("");
    try { await call(`/api/orders/${id}/cancel`, token, {}); }
    catch (err: any) { setError(err.message); }
    await load();
  }

  return <>
    <h2>Orders</h2>
    {!orders.length && <p className="muted">No orders yet.</p>}
    {error && <p className="error">{error}</p>}
    {orders.map(o => <div key={o.order_id} className="order">
      <b>{o.restaurant_name}</b>
      <div>₹{o.total} · {o.order_id}</div>
      <div className={o.status === "CANCELLED" ? "error" : "status"}>{o.status.replaceAll("_", " ")}</div>
      {o.status !== "CANCELLED" && <progress max={STEPS.length} value={STEPS.indexOf(o.status) + 1} />}
      {STEPS.slice(0, 3).includes(o.status) &&
        <button className="link" onClick={() => cancel(o.order_id)}>Cancel order</button>}
    </div>)}
  </>;
}

export function Profile({ token, onSaved }: { token: string; onSaved: () => void }) {
  const [profile, setProfile] = useState<any>(null);
  const [message, setMessage] = useState("");
  useEffect(() => {
    call("/api/profile", token).then(r => r.json()).then(setProfile)
      .catch(err => setMessage(err.message));
  }, []);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f: Record<string, any> = Object.fromEntries(new FormData(e.currentTarget));
    f.budget = Number(f.budget);
    f.allergens = f.allergens.split(",").map((a: string) => a.trim()).filter(Boolean);
    // Keep the saved location only while the city is the same.
    if (f.city === profile.city) { f.lat = profile.lat; f.lng = profile.lng; }
    try {
      setProfile(await (await call("/api/profile", token, f, "PUT")).json());
      setMessage("Saved.");
      onSaved();
    } catch (err: any) { setMessage(err.message); }
  }

  if (!profile) return <p className="muted">{message || "Loading profile…"}</p>;
  return (
    <form className="profile" onSubmit={submit}>
      <h2>Profile</h2>
      <label>Address<input name="address" defaultValue={profile.address} minLength={3} required /></label>
      <label>City<select name="city" defaultValue={profile.city}>{CITIES.map(c => <option key={c}>{c}</option>)}</select></label>
      <label>Food preference<select name="diet" defaultValue={profile.diet}>
        {["veg", "jain", "eggetarian", "nonveg"].map(d => <option key={d}>{d}</option>)}</select></label>
      <label>Allergies<input name="allergens" defaultValue={profile.allergens.join(", ")} /></label>
      <label>Budget (₹)<input name="budget" type="number" min={1} defaultValue={profile.budget} required /></label>
      <button>Save</button>
      {message && <p>{message}</p>}
    </form>
  );
}
