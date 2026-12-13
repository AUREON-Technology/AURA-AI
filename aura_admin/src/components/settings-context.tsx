"use client";

import { createContext, useContext } from "react";

import type { StepUp } from "@/lib/control";

/** The step-up holder for every control-center page (src/lib/control.ts), provided by the shell for a Super Admin. */
export const StepUpContext = createContext<StepUp | null>(null);

export function useStepUp(): StepUp {
  const stepUp = useContext(StepUpContext);
  if (!stepUp) {
    throw new Error("useStepUp outside a Super Admin's console shell");
  }
  return stepUp;
}
