import { useState } from "react";

import { api } from "../api.js";
import { Button, Card, ErrorBox, Field } from "../components.jsx";
import { toQuery } from "../format.js";
import { useAction, useFetch } from "../hooks.js";

/** Find a product (or pick one from the low-stock list), then add or remove units. */
export default function StockForm({ product, onSelect, onAdjusted }) {
  const [search, setSearch] = useState("");

  function submitSearch(event) {
    event.preventDefault();
    setSearch(new FormData(event.currentTarget).get("search").trim());
    onSelect(null);
  }

  return (
    <Card title="Adjust stock">
      <form onSubmit={submitSearch} className="flex items-end gap-2">
        <Field label="Product name or SKU" name="search" type="search" required className="grow" />
        <Button type="submit" kind="secondary">
          Find
        </Button>
      </form>
      {!product && search && <SearchResults search={search} onSelect={onSelect} />}
      {/* The key gives every product a fresh form. */}
      {product && <AdjustForm key={product.product_id} product={product} onSelect={onSelect} onAdjusted={onAdjusted} />}
    </Card>
  );
}

function SearchResults({ search, onSelect }) {
  const { data, error } = useFetch(`/api/admin/inventory/${toQuery({ search, page_size: 5 })}`);

  if (error) return <ErrorBox error={error} />;
  if (!data) return null;
  if (data.count === 0) return <p className="mt-3 text-sm">No product matches.</p>;
  return (
    <ul className="mt-3 text-sm">
      {data.results.map((item) => (
        <li key={item.product_id}>
          <button type="button" className="py-1 text-left text-indigo-700 underline" onClick={() => onSelect(item)}>
            {item.product_name} ({item.sku})
          </button>
        </li>
      ))}
    </ul>
  );
}

function AdjustForm({ product, onSelect, onAdjusted }) {
  const { busy, error, run } = useAction();

  function submit(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const { delta, reason } = Object.fromEntries(new FormData(form));
    run(async () => {
      const body = { delta: Number(delta), reason };
      onSelect(await api.post(`/api/admin/inventory/${product.product_id}/adjust/`, body)); // The new numbers.
      form.reset();
      onAdjusted();
    });
  }

  return (
    <form onSubmit={submit} className="mt-4 border-t border-slate-200 pt-3">
      <p className="text-sm font-medium">{product.product_name}</p>
      <p role="status" className="mb-3 text-sm text-slate-600">
        {product.on_hand} on hand, {product.reserved} reserved, {product.available} available
      </p>
      <div className="flex flex-wrap items-end gap-2">
        <Field label="Change (-3 removes 3)" name="delta" type="number" step="1" required className="w-40" />
        <Field label="Reason" name="reason" maxLength="255" required className="grow" />
        <Button type="submit" disabled={busy}>
          Save
        </Button>
      </div>
      <ErrorBox error={error} />
    </form>
  );
}
