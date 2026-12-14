import { Link, Navigate, useLocation } from "react-router";

import { useAuth } from "../auth.jsx";
import { Button, Card, ErrorBox, Field } from "../components.jsx";
import { useAction } from "../hooks.js";

export default function Login() {
  const { user, isAdmin, login } = useAuth();
  const { busy, error, run } = useAction();
  const location = useLocation();

  // Also runs right after a successful login. `from` is the page that asked for it.
  if (user) return <Navigate to={location.state?.from ?? (isAdmin ? "/dashboard" : "/")} replace />;

  function submit(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    run(() => login(form.get("email"), form.get("password")));
  }

  return (
    <Card title="Log in" className="mx-auto max-w-sm">
      <form onSubmit={submit} className="space-y-3">
        <Field label="Email" name="email" type="email" autoComplete="email" required />
        <Field label="Password" name="password" type="password" autoComplete="current-password" required />
        <ErrorBox error={error} />
        <Button type="submit" disabled={busy}>
          Log in
        </Button>
      </form>
      <p className="mt-4 text-sm">
        New here?{" "}
        <Link to="/register" state={location.state} className="text-indigo-700 underline">
          Create an account
        </Link>
      </p>
    </Card>
  );
}
