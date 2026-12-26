"use client";

import { AnimatePresence, MotionConfig, motion, useReducedMotion } from "motion/react";
import { createContext, useContext, useEffect, useState } from "react";

import { MARK_VIEWBOX, WAVE_PATHS, WHEEL_SPOKES } from "@/components/brand/sarthi-mark";

const SEEN_KEY = "sarthi:intro-seen";
const EASE_OUT = [0.22, 1, 0.36, 1] as const;
const CURTAIN = [0.76, 0, 0.24, 1] as const;

/** Whether the intro has finished, so the hero can start its own entrance right after. */
const IntroContext = createContext(true);
export const useIntroDone = () => useContext(IntroContext);

function alreadySeen(): boolean {
  try {
    return window.sessionStorage.getItem(SEEN_KEY) === "1";
  } catch {
    return false;
  }
}

function markSeen() {
  try {
    window.sessionStorage.setItem(SEEN_KEY, "1");
  } catch {
    // Private windows can refuse storage; the intro just plays again next time.
  }
}

/**
 * The first-visit intro: the Speaking wheel draws itself (rim, spokes, hub, then the voice waves), the
 * name rises in, and a charcoal curtain lifts off the page. Once per browser session, skipped entirely
 * for reduced motion, and a CSS failsafe (.sarthi-intro) clears it if JavaScript never runs.
 */
export function IntroProvider({ children }: { children: React.ReactNode }) {
  const reduce = useReducedMotion();
  const [phase, setPhase] = useState<"playing" | "done">("playing");
  // A repeat visit (or reduced motion) fades the server-rendered cover away instead of playing the curtain.
  const [skipped, setSkipped] = useState(false);

  useEffect(() => {
    if (reduce || alreadySeen()) {
      // Read from session storage, so it can only be known after mount; dropped on the next frame.
      const frame = window.requestAnimationFrame(() => {
        setSkipped(true);
        setPhase("done");
      });
      return () => window.cancelAnimationFrame(frame);
    }
    document.documentElement.style.overflow = "hidden";
    const timer = window.setTimeout(() => {
      markSeen();
      setPhase("done");
    }, 1900);
    return () => {
      window.clearTimeout(timer);
      document.documentElement.style.overflow = "";
    };
  }, [reduce]);

  useEffect(() => {
    if (phase === "done") document.documentElement.style.overflow = "";
  }, [phase]);

  return (
    <MotionConfig reducedMotion="user">
    <IntroContext.Provider value={phase === "done"}>
      <AnimatePresence custom={skipped}>
        {phase === "playing" && (
          <motion.div
            key="intro"
            aria-hidden="true"
            className="sarthi-intro fixed inset-0 z-[100] flex items-center justify-center bg-charcoal"
            custom={skipped}
            variants={{
              exit: (skip: boolean) =>
                skip
                  ? { opacity: 0, transition: { duration: 0.2 } }
                  : { y: "-100%", transition: { duration: 0.7, ease: CURTAIN } },
            }}
            exit="exit"
          >
            <motion.div
              className="flex flex-col items-center gap-5"
              exit={{ opacity: 0, y: -24, transition: { duration: 0.35 } }}
            >
              <IntroWheel />
              <motion.p
                className="font-brand text-3xl font-extrabold tracking-[-0.03em] text-white"
                initial={{ opacity: 0, y: 12, filter: "blur(6px)" }}
                animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
                transition={{ delay: 0.85, duration: 0.6, ease: EASE_OUT }}
              >
                Sarthi <span className="font-normal">Voice AI</span>
              </motion.p>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
      {children}
    </IntroContext.Provider>
    </MotionConfig>
  );
}

function IntroWheel() {
  return (
    <svg viewBox={MARK_VIEWBOX} className="size-24">
      <motion.g
        style={{ originX: "46px", originY: "60px" }}
        initial={{ rotate: -120 }}
        animate={{ rotate: 0 }}
        transition={{ duration: 1.2, ease: EASE_OUT }}
      >
        <motion.circle
          cx="46"
          cy="60"
          r="36"
          fill="none"
          stroke="#F5A524"
          strokeWidth="6"
          initial={{ pathLength: 0 }}
          animate={{ pathLength: 1 }}
          transition={{ duration: 0.7, ease: "easeInOut" }}
        />
        <g stroke="#F5A524" strokeWidth="5" strokeLinecap="round">
          {WHEEL_SPOKES.map(([x1, y1, x2, y2], i) => (
            <motion.line
              key={i}
              x1={x1}
              y1={y1}
              x2={x2}
              y2={y2}
              initial={{ pathLength: 0, opacity: 0 }}
              animate={{ pathLength: 1, opacity: 1 }}
              transition={{ delay: 0.3 + i * 0.04, duration: 0.3, ease: EASE_OUT }}
            />
          ))}
        </g>
      </motion.g>
      <motion.circle
        cx="46"
        cy="60"
        r="7"
        fill="#FFFFFF"
        initial={{ scale: 0 }}
        animate={{ scale: 1 }}
        style={{ originX: "46px", originY: "60px" }}
        transition={{ delay: 0.6, type: "spring", stiffness: 400, damping: 14 }}
      />
      {WAVE_PATHS.map((d, i) => (
        <motion.path
          key={d}
          d={d}
          fill="none"
          stroke="#FFFFFF"
          strokeWidth="6"
          strokeLinecap="round"
          initial={{ pathLength: 0, opacity: 0 }}
          animate={{ pathLength: 1, opacity: 1 }}
          transition={{ delay: 0.75 + i * 0.15, duration: 0.4, ease: EASE_OUT }}
        />
      ))}
    </svg>
  );
}
