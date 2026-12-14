"use client";

import { createContext, useContext } from "react";

import type { Me } from "@/lib/types";

/**
 * The signed-in operator, as the console layout read it from /admin/me on the server. The shell
 * provides it, so a section's tabs and the control-center gate know who is signed in without
 * asking the gateway again.
 */
export const MeContext = createContext<Me | null>(null);

export function useMe(): Me | null {
  return useContext(MeContext);
}
