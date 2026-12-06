"use client";

import { Check, PhoneIncoming } from "lucide-react";
import { AnimatePresence, motion, useInView, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";

import { SarthiMark } from "@/components/brand/sarthi-mark";
import { useIntroDone } from "@/components/landing/intro";
import { cn } from "@/lib/utils";

type Line = { who: "guest" | "sarthi"; text: string };

// An illustrative call at the demo restaurant, in the Hinglish owners actually hear on the phone.
const SCRIPT: Line[] = [
  { who: "guest", text: "Hello, ek chicken dum biryani milegi? Large wali." },
  { who: "sarthi", text: "Haan ji! One chicken dum biryani, large. Saath mein raita add kar doon?" },
  { who: "guest", text: "Haan, ek raita. Aur ek paneer tikka bhi." },
  { who: "sarthi", text: "Biryani large, raita and paneer tikka: ₹720 total. Same address in Borivali?" },
  { who: "guest", text: "Haan, same address." },
  { who: "sarthi", text: "Order placed! Bill aapke WhatsApp pe bhej diya hai." },
];

const ORDER_ITEMS = [
  ["1 × Chicken Dum Biryani (L)", "₹380"],
  ["1 × Raita", "₹60"],
  ["1 × Paneer Tikka", "₹280"],
];

const BARS = 32;
// Fixed per-bar rhythms (no Math.random in render, so server and client draw the same thing).
const BAR_SHAPES = Array.from({ length: BARS }, (_, i) => {
  const a = 0.25 + ((i * 37) % 11) / 14;
  const b = 0.2 + ((i * 53) % 7) / 9;
  return { keys: [0.18, a, b * 0.8, Math.min(1, a + 0.2), 0.18], duration: 0.9 + ((i * 17) % 5) / 10 };
});

/**
 * The hero's product moment: a phone call being answered live. Lines arrive one at a time with a voice
 * visualiser that follows who is speaking, then the order lands as a WhatsApp-style card. Plays while
 * on screen and loops; reduced motion shows the finished call.
 */
export function LiveCall() {
  const reduce = useReducedMotion();
  const introDone = useIntroDone();
  const ref = useRef<HTMLDivElement>(null);
  const inView = useInView(ref, { margin: "-10% 0px" });
  const [shown, setShown] = useState(0);
  const [typing, setTyping] = useState<Line["who"] | null>(null);
  const [orderUp, setOrderUp] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [cycle, setCycle] = useState(0);
  const playing = !reduce && introDone && inView;

  // The call script, on a timeline that restarts each cycle.
  useEffect(() => {
    if (!playing) return;
    const timers: number[] = [
      window.setTimeout(() => {
        setShown(0);
        setOrderUp(false);
        setTyping(null);
        setSeconds(0);
      }, 0),
    ];
    let t = 500;
    SCRIPT.forEach((line, i) => {
      timers.push(window.setTimeout(() => setTyping(line.who), t));
      t += line.who === "sarthi" ? 900 : 650;
      timers.push(
        window.setTimeout(() => {
          setTyping(null);
          setShown(i + 1);
        }, t)
      );
      t += 1300;
    });
    timers.push(window.setTimeout(() => setOrderUp(true), t - 600));
    timers.push(window.setTimeout(() => setCycle((c) => c + 1), t + 4200));
    return () => timers.forEach((id) => window.clearTimeout(id));
  }, [cycle, playing]);

  // The call timer.
  useEffect(() => {
    if (!playing) return;
    const id = window.setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => window.clearInterval(id);
  }, [playing, cycle]);

  // Reduced motion: the finished call, standing still.
  const count = reduce ? SCRIPT.length : shown;
  const orderVisible = reduce || orderUp;
  const speaking: Line["who"] | null = typing ?? (count > 0 && !orderVisible ? SCRIPT[count - 1].who : null);
  const visible = SCRIPT.slice(Math.max(0, count - 4), count);
  const clock = `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;

  return (
    <div ref={ref} className="relative mx-auto w-full max-w-[460px]">
      {/* Sound-wave rings, the logo's waves at hero scale. */}
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 -z-10">
        <div className="absolute top-1/2 left-1/2 size-[560px] -translate-x-1/2 -translate-y-1/2 rounded-full bg-[radial-gradient(circle,rgb(245_165_36/0.22),transparent_62%)] blur-2xl" />
        {[0, 1.2, 2.4].map((delay) => (
          <span
            key={delay}
            className="sarthi-ring absolute top-1/2 left-1/2 size-[520px] -translate-x-1/2 -translate-y-1/2 rounded-full border border-saffron/30"
            style={{ animationDelay: `${delay}s` }}
          />
        ))}
      </div>

      <div className="relative overflow-hidden rounded-[28px] border border-charcoal-line bg-charcoal-raised/90 shadow-[0_40px_120px_-30px_rgb(0_0_0/0.8)] backdrop-blur">
        <div className="flex items-center gap-3 border-b border-charcoal-line px-5 py-4">
          <span className="flex size-10 items-center justify-center rounded-full bg-charcoal ring-1 ring-charcoal-line">
            <SarthiMark variant="dark" className="size-6" title="" />
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate font-brand text-sm font-semibold text-white">Sarthi · Borivali Biryani Centre</p>
            <p className="flex items-center gap-1.5 font-brand text-xs text-ink-soft">
              <PhoneIncoming className="size-3.5 text-saffron" aria-hidden="true" />
              Answered on the first ring
            </p>
          </div>
          <span className="flex items-center gap-1.5 rounded-full bg-white/5 px-2.5 py-1 font-brand text-xs font-semibold text-white tabular-nums">
            <span className="relative flex size-2">
              <span className="absolute inline-flex size-full animate-ping rounded-full bg-saffron opacity-60 motion-reduce:animate-none" />
              <span className="relative inline-flex size-2 rounded-full bg-saffron" />
            </span>
            {reduce ? "LIVE" : clock}
          </span>
        </div>

        <div aria-hidden="true" className="flex h-14 items-center justify-center gap-[3px] px-5">
          {BAR_SHAPES.map((bar, i) => (
            <motion.span
              key={i}
              className={cn(
                "h-10 w-[4px] origin-center rounded-full transition-colors duration-300",
                speaking === "sarthi" ? "bg-saffron" : speaking === "guest" ? "bg-ivory/70" : "bg-white/15"
              )}
              initial={{ scaleY: 0.18 }}
              animate={speaking && playing ? { scaleY: bar.keys } : { scaleY: 0.18 }}
              transition={
                speaking && playing
                  ? { duration: bar.duration, repeat: Infinity, ease: "easeInOut" }
                  : { duration: 0.3 }
              }
            />
          ))}
        </div>

        <div
          className={cn(
            "flex h-[300px] flex-col justify-end gap-2.5 overflow-hidden px-5 transition-[padding] duration-500 sm:pb-5",
            // On phones the order card overlaps the bottom of the call, so the lines lift above it.
            orderVisible ? "pb-24" : "pb-5"
          )}
          role="log"
          aria-label="Example call transcript"
        >
          <AnimatePresence initial={false} mode="popLayout">
            {visible.map((line) => (
              <motion.div
                key={line.text}
                layout={!reduce}
                initial={{ opacity: 0, y: 16, scale: 0.97 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, y: -12 }}
                transition={{ duration: 0.4, ease: [0.22, 1, 0.36, 1] }}
                className={cn("flex", line.who === "sarthi" ? "justify-start" : "justify-end")}
              >
                <div
                  className={cn(
                    "max-w-[82%] rounded-2xl px-3.5 py-2.5 font-brand text-sm leading-snug",
                    line.who === "sarthi"
                      ? "rounded-bl-md bg-charcoal text-white ring-1 ring-charcoal-line"
                      : "rounded-br-md bg-ivory text-charcoal"
                  )}
                >
                  <span
                    className={cn(
                      "mb-0.5 block text-[10px] font-bold tracking-[0.14em] uppercase",
                      line.who === "sarthi" ? "text-saffron" : "text-ink-muted"
                    )}
                  >
                    {line.who === "sarthi" ? "Sarthi" : "Caller"}
                  </span>
                  {line.text}
                </div>
              </motion.div>
            ))}
            {typing && (
              <motion.div
                key="typing"
                layout={!reduce}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                className={cn("flex", typing === "sarthi" ? "justify-start" : "justify-end")}
              >
                <span
                  className={cn(
                    "flex gap-1 rounded-2xl px-3.5 py-3",
                    typing === "sarthi" ? "bg-charcoal ring-1 ring-charcoal-line" : "bg-ivory/90"
                  )}
                >
                  {[0, 1, 2].map((d) => (
                    <motion.span
                      key={d}
                      className={cn("size-1.5 rounded-full", typing === "sarthi" ? "bg-saffron" : "bg-charcoal/60")}
                      animate={{ opacity: [0.3, 1, 0.3] }}
                      transition={{ duration: 0.9, repeat: Infinity, delay: d * 0.15 }}
                    />
                  ))}
                </span>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </div>

      {/* Phones: a fixed slot below the call for the order card, so nothing under the hero jumps when it comes and goes. */}
      <div className="relative h-[124px] sm:h-0">
      <AnimatePresence>
        {orderVisible && (
          <motion.div
            initial={{ opacity: 0, y: 30, scale: 0.92, rotate: -2 }}
            animate={{ opacity: 1, y: 0, scale: 1, rotate: 0 }}
            exit={{ opacity: 0, y: 16, scale: 0.96 }}
            transition={{ type: "spring", stiffness: 260, damping: 22 }}
            className="absolute inset-x-4 -top-16 z-10 rounded-2xl border border-line bg-white p-4 text-charcoal shadow-[0_24px_60px_-20px_rgb(0_0_0/0.6)] sm:inset-x-auto sm:top-auto sm:right-[-28px] sm:-bottom-12 sm:w-[270px]"
          >
            <div className="flex items-center justify-between">
              <p className="font-brand text-[11px] font-bold tracking-[0.14em] text-accent-text uppercase">New order · WhatsApp</p>
              <span className="font-brand text-[11px] text-ink-muted">now</span>
            </div>
            <ul className="mt-2.5 space-y-1">
              {ORDER_ITEMS.map(([item, price]) => (
                <li key={item} className="flex justify-between gap-3 font-brand text-[13px]">
                  <span className="text-ink-muted">{item}</span>
                  <span className="font-medium tabular-nums">{price}</span>
                </li>
              ))}
            </ul>
            <div className="mt-2.5 flex items-center justify-between border-t border-line pt-2.5">
              <span className="font-brand text-sm font-bold">Total</span>
              <span className="font-brand text-sm font-extrabold tabular-nums">₹720</span>
            </div>
            <div className="mt-3 flex flex-wrap gap-1.5">
              <span className="inline-flex items-center gap-1 rounded-full bg-charcoal px-2.5 py-1 font-brand text-[11px] font-semibold text-white">
                <Check className="size-3 text-saffron" aria-hidden="true" /> Sent to kitchen
              </span>
              <span className="inline-flex items-center rounded-full border border-line px-2.5 py-1 font-brand text-[11px] font-medium text-ink-muted">
                Petpooja (beta)
              </span>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
      </div>
    </div>
  );
}
