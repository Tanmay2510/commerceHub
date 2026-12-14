import { Link, useSearchParams } from "react-router";

import { Card, ErrorBox, Loading, Pagination, Status, Table } from "../components.jsx";
import { formatDateTime, formatMoney } from "../format.js";
import { useFetch } from "../hooks.js";

export default function Orders() {
  const [params, setParams] = useSearchParams();
  const page = Number(params.get("page")) || 1;
  const { data, error } = useFetch(`/api/orders/?page=${page}`);

  if (error) return <ErrorBox error={error} />;
  if (!data) return <Loading />;
  return (
    <Card title="My orders">
      {data.count === 0 && <p className="text-sm">You have no orders yet.</p>}
      {data.count > 0 && (
        <Table columns={["Order", "Placed", "Status", "Total"]}>
          {data.results.map((order) => (
            <tr key={order.id}>
              <td>
                <Link to={`/orders/${order.id}`} className="text-indigo-700 underline">
                  {order.order_number}
                </Link>
              </td>
              <td>{formatDateTime(order.created_at)}</td>
              <td>
                <Status value={order.status} />
              </td>
              <td>{formatMoney(order.grand_total)}</td>
            </tr>
          ))}
        </Table>
      )}
      <Pagination data={data} page={page} onChange={(next) => setParams({ page: next })} />
    </Card>
  );
}
