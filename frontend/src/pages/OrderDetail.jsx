import { Link, useParams } from "react-router";

import { api } from "../api.js";
import { Amounts, Button, Card, ErrorBox, Field, Loading, Status, Table } from "../components.jsx";
import { formatDateTime, formatMoney, formatStatus } from "../format.js";
import { useAction, useFetch } from "../hooks.js";

export default function OrderDetail() {
  const { id } = useParams();
  const { data: order, error, setData: setOrder } = useFetch(`/api/orders/${id}/`);

  if (error) return <ErrorBox error={error} />;
  if (!order) return <Loading />;
  return (
    <div className="space-y-4">
      <Card title={`Order ${order.order_number}`}>
        <p className="mb-3 text-sm">
          <Status value={order.status} /> placed {formatDateTime(order.created_at)}
        </p>
        {order.status === "PENDING" && (
          <p className="mb-4 text-sm">
            This order is not paid yet.{" "}
            <Link to={`/orders/${id}/pay`} className="text-indigo-700 underline">
              Pay now
            </Link>
          </p>
        )}
        <Table columns={["Product", "SKU", "Price", "Quantity", "Total"]}>
          {order.items.map((item) => (
            <tr key={item.product_id}>
              <td>{item.product_name}</td>
              <td>{item.sku}</td>
              <td>{formatMoney(item.unit_price)}</td>
              <td>{item.quantity}</td>
              <td>{formatMoney(item.line_total)}</td>
            </tr>
          ))}
        </Table>
        <Amounts
          lines={[
            ["Subtotal", formatMoney(order.subtotal)],
            [order.coupon_code ? `Discount (${order.coupon_code})` : "Discount", formatMoney(order.discount_total)],
            ["Tax", formatMoney(order.tax_total)],
            ["Shipping", formatMoney(order.shipping_total)],
          ]}
          total={formatMoney(order.grand_total)}
        />
      </Card>

      <div className="grid gap-4 md:grid-cols-2">
        <Card title="History">
          <ol className="space-y-2 text-sm">
            {order.history.map((entry) => (
              <li key={entry.created_at + entry.to_status}>
                <strong>{formatStatus(entry.to_status)}</strong>
                {entry.reason && `: ${entry.reason}`}
                <span className="block text-slate-500">{formatDateTime(entry.created_at)}</span>
              </li>
            ))}
          </ol>
        </Card>
        <Card title="Addresses">
          <div className="grid grid-cols-2 gap-4 text-sm">
            <Address title="Shipping" address={order.shipping_address} />
            <Address title="Billing" address={order.billing_address} />
          </div>
        </Card>
      </div>

      {/* Only to avoid a pointless button. The state machine on the server decides (A15). */}
      {["PENDING", "CONFIRMED"].includes(order.status) && <CancelForm order={order} onCancelled={setOrder} />}
    </div>
  );
}

function Address({ title, address }) {
  return (
    <address className="not-italic">
      <span className="text-slate-500">{title}</span>
      <br />
      {address.line1}
      {address.line2 && `, ${address.line2}`}
      <br />
      {address.city}, {address.state} {address.postal_code}
      <br />
      {address.country}
      <br />
      {address.phone}
    </address>
  );
}

function CancelForm({ order, onCancelled }) {
  const { busy, error, run } = useAction();

  function submit(event) {
    event.preventDefault();
    const reason = new FormData(event.currentTarget).get("reason");
    run(async () => onCancelled(await api.post(`/api/orders/${order.id}/cancel/`, { reason })));
  }

  return (
    <Card title="Cancel this order">
      <form onSubmit={submit} className="flex items-end gap-3">
        <Field label="Reason" name="reason" maxLength="255" required className="grow" />
        <Button type="submit" kind="danger" disabled={busy}>
          Cancel order
        </Button>
      </form>
      <ErrorBox error={error} />
    </Card>
  );
}
