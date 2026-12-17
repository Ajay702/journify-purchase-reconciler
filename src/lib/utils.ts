import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export const fmtInt = (x: number) => Math.round(x).toLocaleString("en-GB");

export const signedPct = (x: number, digits = 1) => `${x >= 0 ? "+" : "−"}${Math.abs(x * 100).toFixed(digits)}%`;

export const pct = (x: number, digits = 1) => `${(x * 100).toFixed(digits)}%`;

export const money = (v: number, currency = "GBP") => {
  const sym = { GBP: "£", EUR: "€", USD: "$", AUD: "A$" }[currency] ?? "";
  return `${sym}${v.toFixed(2)}`;
};

export function gap(seconds: number): string {
  const s = Math.abs(seconds);
  if (s < 90) return `${Math.round(s)} s`;
  if (s < 5400) return `${Math.round(s / 60)} min`;
  if (s < 86400 * 2) return `${Math.round(s / 3600)} h`;
  return `${Math.round(s / 86400)} days`;
}

export const SOURCE_LABEL: Record<string, string> = {
  pixel: "Browser pixel",
  server: "Store webhook",
  bnpl: "BNPL callback",
  crm: "CRM upload",
};

export const FAULT_LABEL: Record<string, string> = {
  no_event_id: "no event_id",
  no_order_id: "no order id",
  reload: "page reload",
  display_currency: "shown in local currency",
  rounded: "rounded value",
  instalment_1_of_4: "1st of 4 instalments",
  instalment_1_of_3: "1st of 3 instalments",
  retry: "webhook retry",
  reformatted_id: "id reformatted",
  date_only: "date only",
  upload_time: "uploaded later",
  ex_vat: "net of VAT",
};

export const FIELD_LABEL: Record<string, string> = {
  event_id: "event_id",
  order_id: "Order id",
  amount: "Amount",
  time: "Time gap",
  email: "Email (hashed)",
  phone: "Phone (hashed)",
  fbp: "_fbp cookie",
  event_name: "Event name",
};

export const LEVEL_LABEL: Record<string, string> = {
  equal: "same after cleanup",
  near: "one digit apart",
  different: "different",
  missing: "not on both",
  exact: "same to the penny",
  close: "within rounding",
  instalment: "a 1/3 or 1/4 instalment",
  agree: "match",
  disagree: "differ",
  same: "same",
  "web:<=2m": "under 2 min",
  "web:<=30m": "2 to 30 min",
  "web:<=6h": "30 min to 6 h",
  "web:<=48h": "6 to 48 h",
  "web:>48h": "over 48 h",
  "offline:same_date": "CRM date is the order date",
  "offline:0-2d": "CRM 0 to 2 days later",
  "offline:2-8d": "CRM 2 to 8 days later",
  "offline:outside": "outside the CRM window",
};
