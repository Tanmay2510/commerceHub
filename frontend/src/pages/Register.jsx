import { Navigate, useLocation } from "react-router";

import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Button, Card, ErrorBox, Field } from "../components.jsx";
import { useAction } from "../hooks.js";

export default function Register() {
  const { user, login } = useAuth();
  const { busy, error, run } = useAction();
  const location = useLocation();

  if (user) return <Navigate to={location.state?.from ?? "/"} replace />;

  function submit(event) {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    run(async () => {
      await api.post("/api/auth/register/", data);
      await login(data.email, data.password);
    });
  }

  return (
    <Card title="Create an account" className="mx-auto max-w-sm">
      <form onSubmit={submit} className="space-y-3">
        <Field label="First name" name="first_name" autoComplete="given-name" />
        <Field label="Last name" name="last_name" autoComplete="family-name" />
        <Field label="Email" name="email" type="email" autoComplete="email" required />
        <Field label="Password" name="password" type="password" autoComplete="new-password" required />
        <ErrorBox error={error} />
        <Button type="submit" disabled={busy}>
          Register
        </Button>
      </form>
    </Card>
  );
}
