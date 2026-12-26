"use client";
import { useEffect, useRef, useState } from "react";

// Voice only types into the box and reads replies. The customer still presses Send,
// so ordering follows exactly the same confirmation rules as typing.
export function Voice({ onText, text, reply, busy }: { onText: (text: string) => void; text: string; reply: string; busy: boolean }) {
  const [canListen, setCanListen] = useState(false);
  const [listening, setListening] = useState(false);
  const [speak, setSpeak] = useState(false);
  const [problem, setProblem] = useState("");
  const mic = useRef<any>(null);
  const wasBusy = useRef(false);

  useEffect(() => {
    const w = window as any;
    setCanListen(Boolean(w.SpeechRecognition ?? w.webkitSpeechRecognition));
    return () => { mic.current?.abort(); window.speechSynthesis?.cancel(); };
  }, []);
  // Send hote hi mic band, warna bheja hua text box mein wapas aa sakta hai.
  useEffect(() => { if (busy) mic.current?.abort(); }, [busy]);
  // Read a reply only when it has just finished arriving.
  useEffect(() => {
    if (wasBusy.current && !busy && speak && reply && window.speechSynthesis) {
      const words = new SpeechSynthesisUtterance(reply.replace(/₹/g, "rupees "));
      words.lang = "en-IN";
      window.speechSynthesis.cancel();
      window.speechSynthesis.speak(words);
    }
    wasBusy.current = busy;
  }, [busy, speak, reply]);

  function listen() {
    if (listening) { mic.current?.stop(); return; }
    const w = window as any;
    const Recognition = w.SpeechRecognition ?? w.webkitSpeechRecognition;
    window.speechSynthesis?.cancel(); // do not let the mic hear Genie
    const r = new Recognition();
    r.lang = "en-IN";
    r.interimResults = true; // bolte-bolte text dikhega
    r.continuous = true; // rukne par bhi sunta rahe, Stop dabane tak
    const before = text.trim() ? text.trim() + " " : ""; // pehle se likha hua rakho
    r.onresult = (e: any) => onText(before + Array.from(e.results).map((x: any) => x[0].transcript).join(""));
    r.onend = () => setListening(false);
    r.onerror = (e: any) => { setListening(false); setProblem(e.error); };
    setProblem("");
    mic.current = r;
    r.start();
    setListening(true);
  }

  return <>
    {problem && <span role="alert" style={{ color: "#ffb4a8", fontSize: 12, alignSelf: "center" }}>Mic: {problem}</span>}

    {canListen && <button type="button" className="voice" aria-pressed={listening} disabled={busy} onClick={listen}>
      {listening ? "Stop" : "🎤 Speak"}</button>}
    <button type="button" className="voice" aria-pressed={speak}
      onClick={() => { window.speechSynthesis?.cancel(); setSpeak(!speak); }}>
      {speak ? "🔊 On" : "🔈 Off"}</button>
  </>;
}
