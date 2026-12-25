
"use client";

import { useEffect, useMemo, useState } from "react";
import { call } from "./api";

const FAVES = "twiggy-favourites";

function savedFaves(): string[] {
  try {
    return JSON.parse(localStorage.getItem(FAVES) ?? "[]");
  } catch {
    return [];
  }
}

export function Explore({
  token,
  onCart,
  onlyFaves,
}: {
  token: string;
  onCart: () => void;
  onlyFaves: boolean;
}) {
  const [list, setList] = useState<any[] | null>(null);
  const [open, setOpen] = useState<any>(null);
  const [faves, setFaves] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  const [activeCuisine, setActiveCuisine] = useState("All");
  const [sort, setSort] = useState("recommended");
  const [note, setNote] = useState("");
  const [busyDish, setBusyDish] = useState("");

  useEffect(() => {
    setFaves(savedFaves());
  }, []);

  const get = async (path: string) =>
    (await call(path, token)).json();

  async function search(searchQuery = query) {
    setList(null);
    setOpen(null);
    setNote("");

    try {
      const result = await get(
        "/api/restaurants" +
          (searchQuery.trim()
            ? `?query=${encodeURIComponent(searchQuery.trim())}`
            : "")
      );

      setList(Array.isArray(result) ? result : []);
    } catch (err: any) {
      setList([]);
      setNote(err.message || "Could not load restaurants.");
    }
  }

  async function loadFaves() {
    setList(null);
    setOpen(null);
    setNote("");

    try {
      const ids = savedFaves();

      const found = await Promise.all(
        ids.map((id) =>
          get(`/api/restaurants/${id}/menu`).catch(() => null)
        )
      );

      setList(found.filter(Boolean));
    } catch (err: any) {
      setList([]);
      setNote(err.message);
    }
  }

  useEffect(() => {
    if (onlyFaves) {
      loadFaves();
    } else {
      search("");
    }
  }, [onlyFaves]);

  const cuisines = useMemo(() => {
    if (!list) return ["All"];

    return [
      "All",
      ...Array.from(
        new Set(list.map((r) => r.cuisine).filter(Boolean))
      ).sort(),
    ];
  }, [list]);

  const visibleRestaurants = useMemo(() => {
    if (!list) return [];

    let result = [...list];

    if (activeCuisine !== "All") {
      result = result.filter(
        (r) => r.cuisine === activeCuisine
      );
    }

    if (sort === "rating") {
      result.sort(
        (a, b) => Number(b.rating || 0) - Number(a.rating || 0)
      );
    }

    return result;
  }, [list, activeCuisine, sort]);

  function toggle(id: string) {
    const next = faves.includes(id)
      ? faves.filter((f) => f !== id)
      : [...faves, id];

    setFaves(next);

    try {
      localStorage.setItem(FAVES, JSON.stringify(next));
    } catch {
      // Local storage may be disabled.
    }
  }

  async function add(dish: any) {
    setBusyDish(dish.dish_id);
    setNote("");

    try {
      await call("/api/cart/items", token, {
        dish_id: dish.dish_id,
        quantity: 1,
      });

      setNote(`${dish.name} added to your cart.`);
      onCart();
    } catch (err: any) {
      setNote(err.message || "Could not add this dish.");
    } finally {
      setBusyDish("");
    }
  }

  async function openRestaurant(id: string) {
    setNote("");

    try {
      const menu = await get(
        `/api/restaurants/${id}/menu`
      );
      setOpen(menu);
    } catch (err: any) {
      setNote(err.message);
    }
  }

  const banner = (restaurant: any) => (
    <div className="banner">
      <span>{restaurant.cuisine || "Restaurant"}</span>
    </div>
  );

  if (open) {
    return (
      <div className="page">
        <button
          className="ghost"
          onClick={() => {
            setOpen(null);
            setNote("");
          }}
        >
          ← Back to restaurants
        </button>

        <div style={{ marginTop: 22 }}>
          {banner(open)}

          <div className="row">
            <h2 className="name">{open.name}</h2>

            <button
              className="ghost"
              aria-pressed={faves.includes(open.restaurant_id)}
              onClick={() => toggle(open.restaurant_id)}
            >
              {faves.includes(open.restaurant_id)
                ? "♥ Saved"
                : "♡ Favourite"}
            </button>
          </div>

          <p className="muted">
            ★ {open.rating || "Not rated"} ·{" "}
            {open.cuisine || "Indian cuisine"}
          </p>

          <p className="muted">
            Dishes shown are filtered according to your
            dietary preferences and allergies.
          </p>

          {note && (
            <p role="status" className="status">
              {note}
            </p>
          )}

          <h2 style={{ marginTop: 28 }}>Menu</h2>

          {!open.dishes?.length && (
            <p className="muted">
              No suitable dishes are currently available.
            </p>
          )}

          <div className="dishes">
            {open.dishes?.map((dish: any) => (
              <article
                key={dish.dish_id}
                className="dish"
              >
                <div className="row">
                  <span
                    className={`mark ${dish.veg_type}`}
                    role="img"
                    aria-label={dish.veg_type}
                  />
                  <span className="muted">
                    {dish.veg_type === "veg"
                      ? "Vegetarian"
                      : dish.veg_type === "nonveg"
                        ? "Non-vegetarian"
                        : "Egg"}
                  </span>
                </div>

                <b>{dish.name}</b>

                <div className="row">
                  <strong>₹{dish.price}</strong>
                  <span className="muted">
                    {dish.eta_minutes} min
                  </span>
                </div>

                <button
                  disabled={busyDish === dish.dish_id}
                  onClick={() => add(dish)}
                >
                  {busyDish === dish.dish_id
                    ? "Adding..."
                    : "Add to cart +"}
                </button>
              </article>
            ))}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="page">
      {!onlyFaves ? (
        <>
          <div style={{ marginBottom: 26 }}>
            <p className="muted">DISCOVER GOOD FOOD</p>

            <h2 style={{ fontSize: "1.9rem" }}>
              What are you craving today?
            </h2>

            <p className="muted">
              Find restaurants and dishes that match
              your preferences.
            </p>
          </div>

          <form
            className="bar"
            onSubmit={(e) => {
              e.preventDefault();
              setActiveCuisine("All");
              search();
            }}
          >
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search restaurants, dishes or cuisines..."
            />

            <button type="submit">Search</button>
          </form>
        </>
      ) : (
        <div style={{ marginBottom: 25 }}>
          <p className="muted">YOUR COLLECTION</p>
          <h2 style={{ fontSize: "1.9rem" }}>
            Your favourites ♥
          </h2>
        </div>
      )}

      {!onlyFaves && (
        <div style={{ marginBottom: 24 }}>
          <div className="row" style={{ marginBottom: 12 }}>
            <b>Explore cuisines</b>

            <select
              aria-label="Sort restaurants"
              value={sort}
              onChange={(e) => setSort(e.target.value)}
              style={{ width: "auto" }}
            >
              <option value="recommended">Recommended</option>
              <option value="rating">Top rated</option>
            </select>
          </div>

          <div className="chips">
            {cuisines.map((cuisine) => (
              <button
                key={cuisine}
                type="button"
                onClick={() => setActiveCuisine(cuisine)}
                style={{
                  background:
                    activeCuisine === cuisine
                      ? "var(--primary)"
                      : "white",
                  color:
                    activeCuisine === cuisine
                      ? "white"
                      : "var(--primary)",
                  border:
                    "1px solid var(--line)",
                  borderRadius: 22,
                  padding: "9px 15px",
                }}
              >
                {cuisine}
              </button>
            ))}
          </div>
        </div>
      )}

      {note && (
        <p role="status" className="status">
          {note}
        </p>
      )}

      <div className="row" style={{ marginBottom: 15 }}>
        <h2>
          {onlyFaves
            ? "Saved restaurants"
            : "Available restaurants"}
        </h2>

        {list && (
          <span className="muted">
            {visibleRestaurants.length} found
          </span>
        )}
      </div>

      {!list && (
        <p className="muted">
          Finding restaurants for you...
        </p>
      )}

      {list?.length === 0 && (
        <p className="muted">
          {onlyFaves
            ? "No favourites saved yet. Save a restaurant to see it here."
            : "No open restaurants match your search. Try another dish or cuisine."}
        </p>
      )}

      {list && list.length > 0 &&
        visibleRestaurants.length === 0 && (
          <p className="muted">
            No restaurants match this cuisine filter.
          </p>
        )}

      <div className="cards">
        {visibleRestaurants.map((restaurant) => (
          <div
            key={restaurant.restaurant_id}
            className="card"
          >
            <button
              type="button"
              className="ghost"
              style={{
                alignSelf: "flex-end",
                padding: "5px 9px",
                borderRadius: 20,
              }}
              aria-label="Toggle favourite"
              aria-pressed={faves.includes(
                restaurant.restaurant_id
              )}
              onClick={() =>
                toggle(restaurant.restaurant_id)
              }
            >
              {faves.includes(restaurant.restaurant_id)
                ? "♥"
                : "♡"}
            </button>

            <div
              onClick={() =>
                openRestaurant(restaurant.restaurant_id)
              }
              style={{ cursor: "pointer" }}
            >
              {banner(restaurant)}

              <b style={{ display: "block", marginTop: 8 }}>
                {restaurant.name}
              </b>

              <p className="muted" style={{ margin: "6px 0" }}>
                {restaurant.cuisine || "Restaurant"}
              </p>

              <div className="row">
                <span className="status">
                  ★ {restaurant.rating || "New"}
                </span>

                <span className="muted">
                  View menu →
                </span>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
