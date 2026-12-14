import { useState } from "react";

import { api } from "../api.js";
import { Button, Card, ErrorBox, Field, Pagination, Select, Status, Table } from "../components.jsx";
import { formatDateTime, formatMoney, formatStatus, toQuery } from "../format.js";
import { useAction, useFetch } from "../hooks.js";

const STATUSES = [
  "PENDING",
  "CONFIRMED",
  "PROCESSING",
  "SHIPPED",
  "DELIVERED",
  "CANCELLED",
  "PAYMENT_FAILED",
  "REFUNDED",
];
// What the endpoint accepts (D38). Whether a move is allowed now is the server's decision, so no rules are copied here.
const TARGETS = ["PROCESSING", "SHIPPED", "DELIVERED", "CANCELLED", "REFUNDED"];

export default function AdminOrders({ onChanged }) {
  const [filters, setFilters] = useState({});
  const [page, setPage] = useState(1);
  const [openId, setOpenId] = useState(null); // The order whose status form is open.
  const { data, error, reload } = useFetch(`/api/admin/orders/${toQuery({ ...filters, page })}`);
  const download = useAction();

  function applyFilters(event) {
    event.preventDefault();
    setFilters(Object.fromEntries(new FormData(event.currentTarget)));
    setPage(1);
  }

  function statusChanged() {
    setOpenId(null);
    reload();
    onChanged();
  }

  /** Every order that matches the applied filters, not only this page. */
  function downloadCsv() {
    download.run(async () => {
      const file = await api.getFile(`/api/admin/orders/export/${toQuery(filters)}`);
      const link = document.createElement("a");
      link.href = URL.createObjectURL(file);
      link.download = "orders.csv";
      link.click();
      URL.revokeObjectURL(link.href);
    });
  }

  return (
    <Card title="Orders">
      <form onSubmit={applyFilters} className="mb-4 flex flex-wrap items-end gap-3">
        <Field label="Order number or email" name="search" type="search" />
        <Select label="Status" name="status">
          <option value="">All</option>
          {STATUSES.map((status) => (
            <option key={status} value={status}>
              {formatStatus(status)}
            </option>
          ))}
        </Select>
        <Field label="From" name="date_from" type="date" />
        <Field label="To" name="date_to" type="date" />
        <Select label="Sort by" name="ordering">
          <option value="">Newest</option>
          <option value="created_at">Oldest</option>
          <option value="-grand_total">Highest total</option>
          <option value="grand_total">Lowest total</option>
        </Select>
        <Button type="submit">Apply</Button>
        <Button kind="secondary" disabled={download.busy} onClick={downloadCsv}>
          Download CSV
        </Button>
      </form>
      <ErrorBox error={error ?? download.error} />

      {data && (
        <>
          <Table columns={["Order", "Placed", "Customer", "Status", "Total", ""]}>
            {data.results.map((order) => (
              <tr key={order.id}>
                <td>
                  <a
                    href={`/admin/orders/order/${order.id}/change/`}
                    target="_blank"
                    rel="noreferrer"
                    className="text-indigo-700 underline"
                  >
                    {order.order_number}
                  </a>
                </td>
                <td>{formatDateTime(order.created_at)}</td>
                <td>{order.customer_email}</td>
                <td>
                  <Status value={order.status} />
                </td>
                <td>{formatMoney(order.grand_total)}</td>
                <td>
                  {openId === order.id ? (
                    <StatusForm order={order} onSaved={statusChanged} onClose={() => setOpenId(null)} />
                  ) : (
                    <Button kind="secondary" onClick={() => setOpenId(order.id)}>
                      Change status
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </Table>
          {data.count === 0 && <p className="text-sm">No orders match.</p>}
          <Pagination data={data} page={page} onChange={setPage} />
        </>
      )}
    </Card>
  );
}

function StatusForm({ order, onSaved, onClose }) {
  const { busy, error, run } = useAction();

  function submit(event) {
    event.preventDefault();
    const body = Object.fromEntries(new FormData(event.currentTarget));
    run(async () => {
      await api.post(`/api/admin/orders/${order.id}/transition/`, body);
      onSaved();
    });
  }

  return (
    <form onSubmit={submit}>
      <div className="flex items-end gap-2">
        <Select label="New status" name="to_status" className="w-32 shrink-0">
          {TARGETS.map((status) => (
            <option key={status} value={status}>
              {formatStatus(status)}
            </option>
          ))}
        </Select>
        <Field label="Reason (customer sees it)" name="reason" maxLength="255" required />
        <Button type="submit" disabled={busy}>
          Save
        </Button>
        <Button kind="secondary" onClick={onClose}>
          Close
        </Button>
      </div>
      <ErrorBox error={error} />
    </form>
  );
}
