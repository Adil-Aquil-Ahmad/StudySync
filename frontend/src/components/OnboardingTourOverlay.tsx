import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { X } from "lucide-react";
import { useOnboardingTour, TOUR_STEPS } from "../contexts/OnboardingTourContext";

interface Rect {
  top: number;
  left: number;
  width: number;
  height: number;
}

function measure(target: string): Rect | null {
  const el = document.querySelector(`[data-tour="${target}"]`);
  if (!el) return null;
  const box = el.getBoundingClientRect();
  return { top: box.top, left: box.left, width: box.width, height: box.height };
}

export default function OnboardingTourOverlay() {
  const location = useLocation();
  const { isActive, currentStep, isFirstStep, isLastStep, next, back, skip } = useOnboardingTour();
  const [rect, setRect] = useState<Rect | null>(null);

  const onCorrectRoute = Boolean(isActive && currentStep && currentStep.route === location.pathname);

  useEffect(() => {
    if (!onCorrectRoute || !currentStep) {
      setRect(null);
      return;
    }

    let cancelled = false;
    let attempts = 0;
    const target = currentStep.target;

    function locate() {
      if (cancelled) return;
      const found = measure(target);
      if (found) {
        setRect(found);
      } else if (attempts < 20) {
        attempts += 1;
        setTimeout(locate, 150);
      }
    }
    locate();

    function reposition() {
      const found = measure(target);
      if (found) setRect(found);
    }
    window.addEventListener("resize", reposition);
    window.addEventListener("scroll", reposition, true);
    return () => {
      cancelled = true;
      window.removeEventListener("resize", reposition);
      window.removeEventListener("scroll", reposition, true);
    };
  }, [onCorrectRoute, currentStep]);

  if (!onCorrectRoute || !currentStep || !rect) return null;

  const padding = 8;
  const spotlight = {
    top: rect.top - padding,
    left: rect.left - padding,
    width: rect.width + padding * 2,
    height: rect.height + padding * 2,
  };

  const cursorTop = rect.top + rect.height / 2;
  const cursorLeft = rect.left + rect.width / 2;

  const isTopPlacement = currentStep.placement === "top";
  const tooltipTop = currentStep.placement === "bottom" ? spotlight.top + spotlight.height + 16 : Math.max(spotlight.top - 16, 16);
  const tooltipLeft = currentStep.placement === "right" ? spotlight.left + spotlight.width + 16 : Math.min(spotlight.left, window.innerWidth - 304);
  const tooltipTransform = isTopPlacement ? "translateY(-100%)" : undefined;

  return (
    <div className="fixed inset-0 z-[100]" aria-live="polite">
      <div
        className="pointer-events-none fixed rounded-lg transition-all duration-300 ease-out"
        style={{
          top: spotlight.top,
          left: spotlight.left,
          width: spotlight.width,
          height: spotlight.height,
          boxShadow: "0 0 0 9999px rgba(15, 23, 42, 0.55), 0 0 0 2px #818cf8",
        }}
      />
      <div
        className="pointer-events-none fixed z-[101] transition-all duration-500 ease-out"
        style={{ top: cursorTop - 8, left: cursorLeft - 8 }}
      >
        <div className="h-4 w-4 rounded-full bg-white shadow-lg ring-2 ring-indigo-500" />
      </div>
      <div
        className="fixed z-[102] w-72 rounded-2xl bg-white p-4 shadow-2xl transition-all duration-300 ease-out"
        style={{ top: tooltipTop, left: tooltipLeft, transform: tooltipTransform }}
      >
        <button
          type="button"
          onClick={skip}
          aria-label="Skip tour"
          className="absolute right-2 top-2 text-slate-400 hover:text-slate-600"
        >
          <X className="h-4 w-4" />
        </button>
        <h3 className="pr-5 text-sm font-semibold text-slate-900">{currentStep.title}</h3>
        <p className="mt-1 text-sm text-slate-600">{currentStep.body}</p>
        <div className="mt-3 flex items-center justify-between">
          <span className="text-xs text-slate-400">
            Step {TOUR_STEPS.findIndex((s) => s.id === currentStep.id) + 1} of {TOUR_STEPS.length}
          </span>
          <div className="flex items-center gap-3">
            {!isLastStep && (
              <button
                type="button"
                onClick={skip}
                className="text-xs font-medium text-slate-500 hover:text-slate-700"
              >
                Skip
              </button>
            )}
            {!isFirstStep && (
              <button
                type="button"
                onClick={back}
                className="text-xs font-medium text-slate-500 hover:text-slate-700"
              >
                Back
              </button>
            )}
            <button
              type="button"
              onClick={next}
              className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              {isLastStep ? "Finish" : "Next"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
