import { Link, useNavigate } from "react-router";

import { api } from "../api.js";
import { Amounts, Button, Card, ErrorBox, Field, Loading, Notice, Table } from "../components.jsx";
import { formatMoney } from "../format.js";
import { useAction, useFetch } from "../hooks.js";

export default function Cart() {
  const { data: cart, error, setData: setCart } = useFetch("/api/cart/");
  const { busy, error: actionError, run } = useAction();
  const navigate = useNavigate();

  if (error) return <ErrorBox error={error} />;
  if (!cart) return <Loading />;
  if (cart.items.length === 0) {
    return (
      <Card title="Cart">
        Your cart is empty.{" "}
        <Link to="/" className="text-indigo-700 underline">
          Find something
        </Link>
      </Card>
    );
  }

  // Every cart endpoint answers with the whole cart and its new amounts, so nothing is calculated here.
  const change = (request) => run(async () => setCart(await request()));
  const setQuantity = (item, quantity) => change(() => api.patch(`/api/cart/items/${item.id}/`, { quantity }));

  return (
    <Card title="Cart">
      <CartWarnings cart={cart} />
      <Table columns={["Product", "Price", "Quantity", "Total", ""]}>
        {cart.items.map((item) => (
          <tr key={item.id}>
            <td>
              <Link to={`/products/${item.product_id}`} className="hover:underline">
                {item.name}
              </Link>
            </td>
            <td>{formatMoney(item.unit_price)}</td>
            <td>
              <div className="flex items-center gap-2">
                <Button
                  kind="secondary"
                  aria-label={`One less ${item.name}`}
                  disabled={busy || item.quantity === 1}
                  onClick={() => setQuantity(item, item.quantity - 1)}
                >
                  −
                </Button>
                {item.quantity}
                <Button
                  kind="secondary"
                  aria-label={`One more ${item.name}`}
                  disabled={busy}
                  onClick={() => setQuantity(item, item.quantity + 1)}
                >
                  +
                </Button>
              </div>
            </td>
            <td>{formatMoney(item.line_total)}</td>
            <td>
              <Button
                kind="secondary"
                disabled={busy}
                onClick={() => change(() => api.delete(`/api/cart/items/${item.id}/`))}
              >
                Remove
              </Button>
            </td>
          </tr>
        ))}
      </Table>
      <ErrorBox error={actionError} />

      <div className="mt-4 flex flex-wrap justify-between gap-6">
        <CouponForm cart={cart} busy={busy} change={change} />
        <div>
          <CartAmounts cart={cart} />
          <Button className="mt-3 w-full" disabled={busy} onClick={() => navigate("/checkout")}>
            Check out
          </Button>
        </div>
      </div>
    </Card>
  );
}

function CouponForm({ cart, busy, change }) {
  if (cart.coupon_code) {
    return (
      <p className="text-sm">
        Coupon <strong>{cart.coupon_code}</strong>{" "}
        <Button kind="secondary" disabled={busy} onClick={() => change(() => api.delete("/api/cart/coupon/"))}>
          Remove coupon
        </Button>
      </p>
    );
  }

  function submit(event) {
    event.preventDefault();
    const code = new FormData(event.currentTarget).get("code");
    change(() => api.post("/api/cart/coupon/", { code }));
  }
  return (
    <form onSubmit={submit} className="flex items-end gap-2 self-start">
      <Field label="Coupon code" name="code" required />
      <Button type="submit" kind="secondary" disabled={busy}>
        Apply
      </Button>
    </form>
  );
}

export function CartWarnings({ cart }) {
  return cart.warnings.map((warning) => {
    const item = cart.items.find((row) => row.id === warning.item_id);
    return (
      <Notice key={`${warning.code}-${warning.item_id}`}>
        {item && `${item.name}: `}
        {warning.message}
      </Notice>
    );
  });
}

export function CartAmounts({ cart }) {
  return (
    <Amounts
      lines={[
        ["Subtotal", formatMoney(cart.subtotal)],
        ["Discount", formatMoney(cart.discount)],
        ["Tax", formatMoney(cart.tax)],
        ["Shipping", formatMoney(cart.shipping)],
      ]}
      total={formatMoney(cart.total)}
    />
  );
}
