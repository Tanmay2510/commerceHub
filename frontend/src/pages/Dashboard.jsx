import { useState } from "react";

import { Button, Card, ErrorBox, Loading, Status, Table } from "../components.jsx";
import { formatDateTime, formatMoney } from "../format.js";
import { useFetch } from "../hooks.js";
import AdminOrders from "./AdminOrders.jsx";
import StockForm from "./StockForm.jsx";

export default function Dashboard() {
  const dashboard = useFetch("/api/admin/dashboard/");
  const sales = useFetch("/api/admin/reports/daily-sales/");
  const [product, setProduct] = useState(null); // The one in the stock form.

  function refresh() {
    dashboard.reload();
    sales.reload();
  }

  if (dashboard.error) return <ErrorBox error={dashboard.error} />;
  if (!dashboard.data) return <Loading />;
  const { totals, low_stock, recent_orders, recent_payments } = dashboard.data;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-semibold">Dashboard</h1>
        {/* A normal link: this page belongs to Django, not to React Router. It has its own login. */}
        <a href="/admin/" target="_blank" rel="noreferrer" className="text-sm text-indigo-700 underline">
          Products, categories, coupons and more: Django admin
        </a>
      </div>

      <Totals totals={totals} />
      <AdminOrders onChanged={refresh} />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Low stock">
          <Table columns={["Product", "Available", "Threshold", ""]}>
            {low_stock.map((item) => (
              <tr key={item.product_id}>
                <td>
                  {item.product_name}
                  <span className="block text-xs text-slate-500">{item.sku}</span>
                </td>
                <td>{item.available}</td>
                <td>{item.low_stock_threshold}</td>
                <td>
                  <Button kind="secondary" onClick={() => setProduct(item)}>
                    Adjust
                  </Button>
                </td>
              </tr>
            ))}
          </Table>
          {low_stock.length === 0 && <p className="text-sm">Nothing is running low.</p>}
        </Card>

        <div className="space-y-4">
          <StockForm product={product} onSelect={setProduct} onAdjusted={refresh} />
          <Card title="Daily sales, last 30 days">
            <ErrorBox error={sales.error} />
            <Table columns={["Day", "Orders", "Revenue"]}>
              {sales.data?.results.map((day) => (
                <tr key={day.date}>
                  <td>{day.date}</td>
                  <td>{day.orders}</td>
                  <td>{formatMoney(day.revenue)}</td>
                </tr>
              ))}
            </Table>
            {sales.data?.results.length === 0 && <p className="text-sm">No sales in this period.</p>}
          </Card>
        </div>

        <Card title="Recent orders">
          <Table columns={["Order", "Status", "Total"]}>
            {recent_orders.map((order) => (
              <tr key={order.id}>
                <td>
                  <span className="whitespace-nowrap">{order.order_number}</span>
                  <span className="block text-xs text-slate-500">{order.customer_email}</span>
                  <span className="block text-xs text-slate-500">{formatDateTime(order.created_at)}</span>
                </td>
                <td>
                  <Status value={order.status} />
                </td>
                <td>{formatMoney(order.grand_total)}</td>
              </tr>
            ))}
          </Table>
        </Card>

        <Card title="Recent payments">
          <Table columns={["Order", "Payment", "Refund", "Amount"]}>
            {recent_payments.map((payment) => (
              <tr key={payment.id}>
                <td>
                  <span className="whitespace-nowrap">{payment.order_number}</span>
                  <span className="block text-xs text-slate-500">{payment.customer_email}</span>
                  <span className="block text-xs text-slate-500">{formatDateTime(payment.created_at)}</span>
                </td>
                <td>
                  <Status value={payment.status} />
                </td>
                <td>{payment.refund_status === "NONE" ? "-" : <Status value={payment.refund_status} />}</td>
                <td>{formatMoney(payment.amount)}</td>
              </tr>
            ))}
          </Table>
        </Card>
      </div>
    </div>
  );
}

function Totals({ totals }) {
  const cards = [
    ["Revenue", formatMoney(totals.revenue)],
    ["Orders", totals.orders],
    ["Pending", totals.pending_orders],
    ["Cancelled", totals.cancelled_orders],
    ["Customers", totals.customers],
    ["Active products", totals.active_products],
    ["Low stock", totals.low_stock_products],
  ];
  return (
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
      {cards.map(([name, value]) => (
        <div key={name} className="rounded-lg border border-slate-200 bg-white p-3">
          <dt className="text-xs text-slate-500">{name}</dt>
          <dd className="text-lg font-semibold">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
