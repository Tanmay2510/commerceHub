// Display only. Amounts arrive from the API as text such as "1280.00" and are never calculated with.

const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const dateTime = new Intl.DateTimeFormat("en-IN", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "Asia/Kolkata", // Like the reports (A29).
});

export const formatMoney = (amount) => rupees.format(amount);
export const formatDateTime = (iso) => dateTime.format(new Date(iso));

/** "PAYMENT_FAILED" -> "Payment failed" */
export function formatStatus(status) {
  return status[0] + status.slice(1).toLowerCase().replaceAll("_", " ");
}

/** toQuery({ search: "lamp", page: "" }) -> "?search=lamp". Empty values are left out. */
export function toQuery(params) {
  const filled = Object.entries(params).filter(([, value]) => value);
  return filled.length ? `?${new URLSearchParams(filled)}` : "";
}
