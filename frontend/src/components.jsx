import { errorLines } from "./api.js";
import { formatStatus } from "./format.js";

const BUTTON_STYLES = {
  primary: "bg-indigo-600 text-white hover:bg-indigo-700",
  secondary: "border border-slate-300 bg-white hover:bg-slate-100",
  danger: "bg-red-600 text-white hover:bg-red-700",
};

export function Button({ kind = "primary", className = "", ...props }) {
  return (
    <button
      type="button"
      className={`rounded px-3 py-1.5 text-sm font-medium disabled:opacity-50 ${BUTTON_STYLES[kind]} ${className}`}
      {...props}
    />
  );
}

const FIELD_STYLE = "rounded border border-slate-300 bg-white px-2 py-1.5 text-sm";

/** <Field label="Email" name="email" type="email" required /> */
export function Field({ label, className = "", ...props }) {
  return (
    <label className={`block text-sm ${className}`}>
      <span className="mb-1 block text-slate-600">{label}</span>
      <input className={`${FIELD_STYLE} w-full`} {...props} />
    </label>
  );
}

export function Select({ label, className = "", children, ...props }) {
  return (
    <label className={`block text-sm ${className}`}>
      <span className="mb-1 block text-slate-600">{label}</span>
      <select className={`${FIELD_STYLE} w-full`} {...props}>
        {children}
      </select>
    </label>
  );
}

export function Card({ title, className = "", children }) {
  return (
    <section className={`rounded-lg border border-slate-200 bg-white p-4 ${className}`}>
      {title && <h2 className="mb-3 font-semibold">{title}</h2>}
      {children}
    </section>
  );
}

export function ErrorBox({ error }) {
  if (!error) return null;
  return (
    <div role="alert" className="my-3 rounded border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-800">
      {errorLines(error).map((line) => (
        <p key={line}>{line}</p>
      ))}
    </div>
  );
}

export const Notice = ({ children }) => (
  <p className="my-3 rounded border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">{children}</p>
);

export const Loading = () => <p className="p-4 text-slate-500">Loading…</p>;

const STATUS_COLOURS = {
  PENDING: "bg-amber-100 text-amber-800",
  INITIATED: "bg-amber-100 text-amber-800",
  REFUND_PENDING: "bg-amber-100 text-amber-800",
  CANCELLED: "bg-slate-200 text-slate-700",
  REFUNDED: "bg-slate-200 text-slate-700",
  PAYMENT_FAILED: "bg-red-100 text-red-800",
  FAILED: "bg-red-100 text-red-800",
};

export function Status({ value }) {
  const colour = STATUS_COLOURS[value] ?? "bg-green-100 text-green-800";
  return (
    <span className={`rounded px-2 py-0.5 text-xs font-medium whitespace-nowrap ${colour}`}>{formatStatus(value)}</span>
  );
}

/** columns: ["Order", "Total"]; children: the <tr> rows. */
export function Table({ columns, children }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm [&_td]:border-t [&_td]:border-slate-100 [&_td]:py-2 [&_td]:pr-4">
        <thead className="text-slate-500">
          <tr>
            {columns.map((column) => (
              <th key={column} className="pr-4 pb-2 font-medium">
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

/** `data` is a page from the API: {count, next, previous, results}. */
export function Pagination({ data, page, onChange }) {
  if (!data.next && !data.previous) return null;
  return (
    <nav className="mt-4 flex items-center gap-3 text-sm" aria-label="Pages">
      <Button kind="secondary" disabled={!data.previous} onClick={() => onChange(page - 1)}>
        Previous
      </Button>
      <span>
        Page {page} ({data.count} in total)
      </span>
      <Button kind="secondary" disabled={!data.next} onClick={() => onChange(page + 1)}>
        Next
      </Button>
    </nav>
  );
}

/** The amounts of a cart or an order, as calculated by the API. `lines` is [["Subtotal", "₹200.00"], ...]. */
export function Amounts({ lines, total }) {
  return (
    <dl className="ml-auto w-64 text-sm">
      {lines.map(([name, amount]) => (
        <div key={name} className="flex justify-between py-0.5">
          <dt className="text-slate-600">{name}</dt>
          <dd>{amount}</dd>
        </div>
      ))}
      <div className="mt-1 flex justify-between border-t border-slate-200 pt-1 font-semibold">
        <dt>Total</dt>
        <dd>{total}</dd>
      </div>
    </dl>
  );
}
