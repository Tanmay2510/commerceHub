import { useState } from "react";
import { Link, useNavigate } from "react-router";

import { api } from "../api.js";
import { Button, Card, ErrorBox, Field, Loading, Select } from "../components.jsx";
import { useAction, useFetch, useIdempotencyKey } from "../hooks.js";
import { CartAmounts, CartWarnings } from "./Cart.jsx";

export default function Checkout() {
  const cart = useFetch("/api/cart/");
  const addresses = useFetch("/api/addresses/?page_size=100");
  const [shippingId, setShippingId] = useState(null);
  const [billingId, setBillingId] = useState(""); // Empty means the same as shipping (A13).
  const [adding, setAdding] = useState(false);
  const { busy, error, run } = useAction();
  const keyFor = useIdempotencyKey();
  const navigate = useNavigate();

  if (cart.error || addresses.error) return <ErrorBox error={cart.error ?? addresses.error} />;
  if (!cart.data || !addresses.data) return <Loading />;

  const saved = addresses.data.results; // The default address comes first.
  const shipping = shippingId ?? saved[0]?.id;

  function addressSaved(address) {
    setShippingId(address.id);
    setAdding(false);
    addresses.reload();
  }

  function placeOrder() {
    const body = { shipping_address_id: shipping };
    if (billingId) body.billing_address_id = Number(billingId);
    run(async () => {
      const order = await api.post("/api/checkout/", body, { "Idempotency-Key": keyFor(body) });
      navigate(`/orders/${order.id}/pay`, { replace: true });
    });
  }

  return (
    <div className="grid gap-4 md:grid-cols-3">
      <Card title="Shipping address" className="md:col-span-2">
        {saved.map((address) => (
          <label key={address.id} className="flex gap-2 py-1.5 text-sm">
            <input
              type="radio"
              name="shipping"
              checked={address.id === shipping}
              onChange={() => setShippingId(address.id)}
            />
            {addressText(address)}
          </label>
        ))}
        {adding || saved.length === 0 ? (
          <AddressForm onSaved={addressSaved} onCancel={saved.length > 0 ? () => setAdding(false) : null} />
        ) : (
          <Button kind="secondary" className="mt-2" onClick={() => setAdding(true)}>
            Add an address
          </Button>
        )}
        {saved.length > 1 && (
          <Select
            label="Billing address"
            className="mt-4"
            value={billingId}
            onChange={(event) => setBillingId(event.target.value)}
          >
            <option value="">Same as shipping</option>
            {saved.map((address) => (
              <option key={address.id} value={address.id}>
                {addressText(address)}
              </option>
            ))}
          </Select>
        )}
      </Card>

      <Card title="Summary">
        <CartWarnings cart={cart.data} />
        <ul className="mb-3 text-sm">
          {cart.data.items.map((item) => (
            <li key={item.id}>
              {item.quantity} × {item.name}
            </li>
          ))}
        </ul>
        <CartAmounts cart={cart.data} />
        {/* The server decides whether the order is possible. Its answer lists every problem. */}
        <ErrorBox error={error} />
        <Button className="mt-3 w-full" disabled={busy || !shipping} onClick={placeOrder}>
          {busy ? "Placing order…" : "Place order"}
        </Button>
        <Link to="/cart" className="mt-3 block text-center text-sm text-indigo-700 underline">
          Back to cart
        </Link>
      </Card>
    </div>
  );
}

function addressText({ label, line1, line2, city, state, postal_code, country }) {
  const text = [line1, line2, city, `${state} ${postal_code}`, country].filter(Boolean).join(", ");
  return label ? `${label}: ${text}` : text;
}

function AddressForm({ onSaved, onCancel }) {
  const { busy, error, run } = useAction();

  function submit(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    // A checkbox that is not ticked is missing from the form data.
    const data = { ...Object.fromEntries(form), is_default: form.has("is_default") };
    run(async () => onSaved(await api.post("/api/addresses/", data)));
  }

  return (
    <form onSubmit={submit} className="mt-3 grid gap-3 sm:grid-cols-2">
      <Field label="Label (optional)" name="label" placeholder="Home" />
      <Field label="Phone" name="phone" type="tel" autoComplete="tel" required />
      <Field label="Address line 1" name="line1" autoComplete="address-line1" required />
      <Field label="Address line 2 (optional)" name="line2" autoComplete="address-line2" />
      <Field label="City" name="city" required />
      <Field label="State" name="state" required />
      <Field label="Postal code" name="postal_code" autoComplete="postal-code" required />
      <Field label="Country" name="country" defaultValue="India" required />
      <label className="flex items-center gap-2 text-sm sm:col-span-2">
        <input type="checkbox" name="is_default" /> Use as my default address
      </label>
      <div className="sm:col-span-2">
        <ErrorBox error={error} />
        <Button type="submit" disabled={busy}>
          Save address
        </Button>{" "}
        {onCancel && (
          <Button kind="secondary" onClick={onCancel}>
            Cancel
          </Button>
        )}
      </div>
    </form>
  );
}
