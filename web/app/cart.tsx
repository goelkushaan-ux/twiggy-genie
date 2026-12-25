"use client";
import { useEffect, useState } from "react";
import { call } from "./api";

// Checkout without the AI: the same two steps the server always requires (preview, then place).
export function Cart({ token, cart, onEmpty, onPlaced, onChanged }:
  { token: string; cart: any; onEmpty: () => void; onPlaced: () => void; onChanged: () => void }) {
  const [preview, setPreview] = useState<any>(null);
  const [agreed, setAgreed] = useState(false); // the extra yes for a high-value order
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // A changed cart makes the old preview useless, so drop it.
  useEffect(() => { setPreview(null); setAgreed(false); }, [cart?.version]);

  async function run(step: () => Promise<void>) {
    setBusy(true); setError("");
    try { await step(); }
    catch (err: any) { setError(err.message); setPreview(null); setAgreed(false); }
    setBusy(false);
  }
  const review = () => run(async () => setPreview(await (await call("/api/orders/preview", token, {})).json()));
  const place = () => run(async () => {
    await call("/api/orders", token, { confirmation_id: preview.confirmation_id, acknowledge_high_value: agreed });
    setPreview(null);
    onPlaced();
  });

  // Quantity 0 removes the dish. The page re-reads the cart afterwards.
  const setQuantity = (dishId: string, quantity: number) => run(async () => {
    await call(`/api/cart/items/${dishId}`, token, { quantity }, "PATCH");
    onChanged();
  });

  if (!cart?.items?.length) return <><h2>Your cart</h2><p className="muted">Your cart is empty. Ask Genie or browse Explore.</p></>;
  return <>
    <h2>Your cart</h2>
    <b>{cart.restaurant_name}</b>
    {cart.items.map((i: any) => <div key={i.dish_id} className="row">
      <span>{i.name}<br /><span className="muted">₹{i.line_total}</span></span>
      <span className="qty">
        <button className="ghost" aria-label={`One less ${i.name}`} disabled={busy} onClick={() => setQuantity(i.dish_id, i.quantity - 1)}>−</button>
        {i.quantity}
        <button className="ghost" aria-label={`One more ${i.name}`} disabled={busy} onClick={() => setQuantity(i.dish_id, i.quantity + 1)}>+</button>
        <button className="ghost" disabled={busy} onClick={() => setQuantity(i.dish_id, 0)}>Remove</button>
      </span></div>)}
    <div className="row"><span>Delivery</span><span>₹{cart.delivery_fee}</span></div>
    <div className="row total"><span>Total</span><span>₹{cart.total}</span></div>
    {cart.over_budget && <p className="error">Above your ₹{cart.budget} budget</p>}
    {error && <p className="error" role="alert">{error}</p>}
    {!preview ? <button disabled={busy} onClick={review}>{busy ? "Please wait…" : "Review order"}</button> : <>
      <p>Deliver to: {preview.address}<br />Arrives in about {preview.eta_minutes} min</p>
      {preview.requires_high_value_ack && <label>
        <input type="checkbox" checked={agreed} onChange={e => setAgreed(e.target.checked)} /> I confirm this high-value order of ₹{preview.total}</label>}
      <button disabled={busy || (preview.requires_high_value_ack && !agreed)} onClick={place}>
        {busy ? "Placing…" : `Place order, ₹${preview.total}`}</button>
    </>}
    <button className="ghost" disabled={busy} onClick={onEmpty}>Empty cart</button>
  </>;
}
