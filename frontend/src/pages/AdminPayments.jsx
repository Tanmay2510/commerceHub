import { useState } from "react";

import { api } from "../api.js";
import { Button, Card, ErrorBox, Field, Pagination, Select, Status, Table } from "../components.jsx";
import { formatDateTime, formatMoney, toQuery } from "../format.js";
import { useAction, useFetch } from "../hooks.js";

export default function AdminPayments() {
  const [filters, setFilters] = useState({});
  const [page, setPage] = useState(1);
  const [openId, setOpenId] = useState(null); // The payment whose refund form is open.
  const { data, error, reload } = useFetch(`/api/admin/payments/${toQuery({ ...filters, page })}`);

  function applyFilters(event) {
    event.preventDefault();
    setFilters(Object.fromEntries(new FormData(event.currentTarget)));
    setPage(1);
  }

  function refunded() {
    setOpenId(null);
    reload();
  }

  return (
    <Card title="Payments">
      <p className="mb-4 text-sm text-slate-600">
        “Refund pending” means that the money arrived after the order was cancelled, so it has to be paid back.
      </p>
      <form onSubmit={applyFilters} className="mb-4 flex flex-wrap items-end gap-3">
        <Field label="Order, email or transaction" name="search" type="search" />
        <Select label="Payment" name="status">
          <option value="">All</option>
          <option value="INITIATED">Initiated</option>
          <option value="SUCCEEDED">Succeeded</option>
          <option value="FAILED">Failed</option>
        </Select>
        <Select label="Refund" name="refund_status">
          <option value="">All</option>
          <option value="REFUND_PENDING">Refund pending</option>
          <option value="REFUNDED">Refunded</option>
        </Select>
        <Button type="submit">Apply</Button>
      </form>
      <ErrorBox error={error} />

      {data && (
        <>
          <Table columns={["Order", "Customer", "Order status", "Payment", "Refund", "Amount", ""]}>
            {data.results.map((payment) => (
              <tr key={payment.id}>
                <td>
                  <span className="whitespace-nowrap">{payment.order_number}</span>
                  <span className="block text-xs text-slate-500">{formatDateTime(payment.created_at)}</span>
                </td>
                <td>{payment.customer_email}</td>
                <td>
                  <Status value={payment.order_status} />
                </td>
                <td>
                  <Status value={payment.status} />
                </td>
                <td>{payment.refund_status === "NONE" ? "-" : <Status value={payment.refund_status} />}</td>
                <td>{formatMoney(payment.amount)}</td>
                <td>
                  {openId === payment.id ? (
                    <RefundForm payment={payment} onRefunded={refunded} onClose={() => setOpenId(null)} />
                  ) : (
                    // Whether a refund is allowed now is the server's decision (A69). This only hides pointless buttons.
                    payment.status === "SUCCEEDED" &&
                    payment.refund_status !== "REFUNDED" && (
                      <Button kind="secondary" onClick={() => setOpenId(payment.id)}>
                        Refund
                      </Button>
                    )
                  )}
                </td>
              </tr>
            ))}
          </Table>
          {data.count === 0 && <p className="text-sm">No payments match.</p>}
          <Pagination data={data} page={page} onChange={setPage} />
        </>
      )}
    </Card>
  );
}

function RefundForm({ payment, onRefunded, onClose }) {
  const { busy, error, run } = useAction();

  function submit(event) {
    event.preventDefault();
    const reason = new FormData(event.currentTarget).get("reason");
    run(async () => {
      await api.post(`/api/admin/payments/${payment.id}/refund/`, { reason });
      onRefunded();
    });
  }

  return (
    <form onSubmit={submit}>
      <div className="flex flex-wrap items-end gap-2">
        <Field label="Reason" name="reason" maxLength="255" required className="w-full" />
        <Button type="submit" kind="danger" disabled={busy} className="whitespace-nowrap">
          Refund {formatMoney(payment.amount)}
        </Button>
        <Button kind="secondary" onClick={onClose}>
          Close
        </Button>
      </div>
      <ErrorBox error={error} />
    </form>
  );
}
