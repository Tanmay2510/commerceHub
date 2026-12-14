import { Link, Navigate, useNavigate, useParams } from "react-router";

import { api } from "../api.js";
import { Button, Card, ErrorBox, Loading } from "../components.jsx";
import { formatMoney } from "../format.js";
import { useAction, useFetch, useIdempotencyKey } from "../hooks.js";

/** Stands in for the payment provider's page. The order is only confirmed by the webhook behind it (D20). */
export default function Payment() {
  const { id } = useParams();
  const { data: order, error } = useFetch(`/api/orders/${id}/`);
  const { busy, error: payError, run } = useAction();
  const keyFor = useIdempotencyKey();
  const navigate = useNavigate();

  if (error) return <ErrorBox error={error} />;
  if (!order) return <Loading />;
  if (order.status !== "PENDING") return <Navigate to={`/orders/${id}`} replace />;

  function pay(outcome) {
    run(async () => {
      const payment = await startPayment();
      await api.post(`/api/payments/simulate/${payment.transaction_ref}/`, { outcome });
      navigate(`/orders/${id}`, { replace: true });
    });
  }

  async function startPayment() {
    const body = { order_id: order.id };
    try {
      return await api.post("/api/payments/", body, { "Idempotency-Key": keyFor(body) });
    } catch (error) {
      // Started earlier, for example before a page reload, so the key is gone. Continue with that payment (D36).
      if (error.code !== "PAYMENT_IN_PROGRESS") throw error;
      return api.get(`/api/payments/${error.details.payment_id}/`);
    }
  }

  return (
    <Card title="Payment" className="mx-auto max-w-md">
      <p className="text-sm text-slate-600">Order {order.order_number}</p>
      <p className="my-3 text-2xl font-semibold">{formatMoney(order.grand_total)}</p>
      <p className="mb-4 text-sm">This is a simulated payment. No real money is involved. Choose what should happen:</p>
      <div className="flex gap-3">
        <Button disabled={busy} onClick={() => pay("success")}>
          Payment succeeds
        </Button>
        <Button kind="danger" disabled={busy} onClick={() => pay("failure")}>
          Payment fails
        </Button>
      </div>
      <ErrorBox error={payError} />
      <Link to={`/orders/${id}`} className="mt-4 block text-sm text-indigo-700 underline">
        Pay later
      </Link>
    </Card>
  );
}
