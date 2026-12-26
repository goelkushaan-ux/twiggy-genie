"use client";
import { useEffect, useState } from "react";
import { call } from "./api";

// Suggestions from the time of day and the weather in the customer's city. They only fill in a
// request: search, diet and allergy checks still happen on the server.
const CITIES: Record<string, [number, number]> = {
  Bengaluru: [12.97, 77.59], Chennai: [13.08, 80.27], Delhi: [28.61, 77.21],
  Hyderabad: [17.39, 78.49], Mumbai: [19.08, 72.88], Pune: [18.52, 73.86],
};

function mealNow(): [string, string] {
  const hour = Number(new Intl.DateTimeFormat("en-GB", { hour: "2-digit", hourCycle: "h23", timeZone: "Asia/Kolkata" }).format(new Date()));
  if (hour >= 5 && hour < 11) return ["Breakfast time", "Idli Sambar"];
  if (hour >= 11 && hour < 16) return ["Lunch time", "Veg Thali"];
  if (hour >= 16 && hour < 19) return ["Snack time", "Pani Puri"];
  if (hour >= 19 && hour < 23) return ["Dinner time", "Paneer Butter Masala"];
  return ["Late night", "Chocolate Brownie"];
}

function forWeather(temp: number, rain: number): [string, string] | null {
  if (rain > 0) return ["It is raining", "Pav Bhaji"];
  if (temp >= 30) return ["It is hot", "Rasmalai"];
  if (temp <= 18) return ["It is cold", "Dal Makhani"];
  return null;
}

export function ForNow({ token, busy, onPick }: { token: string; busy: boolean; onPick: (text: string) => void }) {
  const [ideas, setIdeas] = useState<[string, string][]>(() => [mealNow()]);
  const [temp, setTemp] = useState<number | null>(null);

  useEffect(() => {
    let gone = false;
    (async () => {
      try {
        const { city } = await (await call("/api/profile", token)).json();
        const at = CITIES[city];
        if (!at) return;
        // Only the city's coordinates are sent out, nothing about the customer.
        const res = await fetch(`https://api.open-meteo.com/v1/forecast?latitude=${at[0]}&longitude=${at[1]}&current=temperature_2m,precipitation`);
        const { current } = await res.json();
        if (gone || typeof current?.temperature_2m !== "number") return;
        setTemp(Math.round(current.temperature_2m));
        const extra = forWeather(current.temperature_2m, current.precipitation);
        if (extra) setIdeas([mealNow(), extra]);
      } catch { /* no weather: the time suggestion still shows */ }
    })();
    return () => { gone = true; };
  }, [token]);

  return <>
    <div className="suggestion-heading">FOR RIGHT NOW{temp === null ? "" : `, ${temp}°C`}</div>
    <div className="chips suggestion-list">
      {ideas.map(([why, dish]) =>
        <button key={dish} disabled={busy} onClick={() => onPick(`Show me ${dish}`)}>{why}: {dish}</button>)}
    </div>
    {temp !== null && <small className="muted">Weather by <a href="https://open-meteo.com/">Open-Meteo.com</a></small>}
  </>;
}
