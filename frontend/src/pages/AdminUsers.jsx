import { useState } from "react";

import { api } from "../api.js";
import { Button, Card, ErrorBox, Field, Pagination, Select, Table } from "../components.jsx";
import { formatDateTime, formatStatus, toQuery } from "../format.js";
import { useAction, useFetch } from "../hooks.js";

export default function AdminUsers() {
  const [filters, setFilters] = useState({});
  const [page, setPage] = useState(1);
  const { data, error, reload } = useFetch(`/api/admin/users/${toQuery({ ...filters, page })}`);
  const { busy, error: actionError, run } = useAction();

  function applyFilters(event) {
    event.preventDefault();
    setFilters(Object.fromEntries(new FormData(event.currentTarget)));
    setPage(1);
  }

  /** The API refuses changes to yourself, and to other admins unless you are a super admin (A35). */
  function setActive(user, isActive) {
    const question = `Deactivate ${user.email}? They are locked out at once.`;
    if (!isActive && !window.confirm(question)) return;
    run(async () => {
      await api.patch(`/api/admin/users/${user.id}/`, { is_active: isActive });
      reload();
    });
  }

  return (
    <Card title="Users">
      <form onSubmit={applyFilters} className="mb-4 flex flex-wrap items-end gap-3">
        <Field label="Name or email" name="search" type="search" />
        <Select label="Role" name="role">
          <option value="">All</option>
          <option value="CUSTOMER">Customer</option>
          <option value="ADMIN">Admin</option>
          <option value="SUPER_ADMIN">Super admin</option>
        </Select>
        <Select label="Access" name="is_active">
          <option value="">All</option>
          <option value="true">Active</option>
          <option value="false">Deactivated</option>
        </Select>
        <Button type="submit">Apply</Button>
      </form>
      <ErrorBox error={error ?? actionError} />

      {data && (
        <>
          <Table columns={["Email", "Name", "Role", "Registered", "Access", ""]}>
            {data.results.map((user) => (
              <tr key={user.id}>
                <td>{user.email}</td>
                <td>
                  {user.first_name} {user.last_name}
                </td>
                <td>{formatStatus(user.role)}</td>
                <td>{formatDateTime(user.created_at)}</td>
                <td>{user.is_active ? "Active" : "Deactivated"}</td>
                <td>
                  <Button kind="secondary" disabled={busy} onClick={() => setActive(user, !user.is_active)}>
                    {user.is_active ? "Deactivate" : "Activate"}
                  </Button>
                </td>
              </tr>
            ))}
          </Table>
          {data.count === 0 && <p className="text-sm">No users match.</p>}
          <Pagination data={data} page={page} onChange={setPage} />
        </>
      )}
    </Card>
  );
}
