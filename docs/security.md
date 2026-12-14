# CommerceHub: security

What protects the API, where it is in the code, and what was left out. Added in Slice 11.

## Who may call what

Every endpoint needs a login unless its view says otherwise (`DEFAULT_PERMISSION_CLASSES` in `config/settings/base.py`). So a forgotten
permission closes an endpoint instead of opening it.

`apps/core/tests/test_permission_matrix.py` lists every URL and method of the API with the expected status for five callers: not logged in,
another customer, the customer who owns the object, an admin and a super admin. It reads the list of endpoints from `urls.py` itself,
so **a new endpoint fails the test until somebody writes down who may use it.**

- 401: not logged in. 403: logged in, but the wrong role. 404: another customer's object (D27).
- The tests send no body, so a 400 means "let in, and then the empty body was refused".

## Login limits (throttling)

| Endpoint | Limit per IP address |
|---|---|
| Login | 10 per minute |
| Register | 20 per hour |
| Password reset, both steps together | 10 per hour |

Above the limit the answer is 429 `THROTTLED` with a `Retry-After` header. The right password is refused too, so a guesser learns nothing.

**`NUM_PROXIES` must be right.** Behind Nginx every request seems to come from Nginx. The visitor's address is then in the header
`X-Forwarded-For`, but a visitor can send that header too.

- 0 (the default): the header is ignored. Right without a proxy. Behind a proxy all visitors would share one limit.
- 1: the last address in the header is used, the one that our own proxy added. Anything before it is not trusted.

**Limits of this solution:**
- The counts are in each process's own memory. With 2 Gunicorn workers a visitor gets up to twice the limit, and a restart resets it. On
  Vercel every running container counts for itself too. With Redis as Django's cache the count would be shared. Not added here (see "Deliberately not done" in `decisions.md`).
- It counts addresses, not accounts. Somebody with many addresses can still try one account slowly.
- The login page of Django admin is not limited, because it is not a DRF view.

## What responses never contain

- Every serializer names its fields one by one. A new column in a model does not appear in the API by itself.
- `test_no_response_contains_a_secret_field` reads the OpenAPI document and fails if a response has a password, token, idempotency key, or webhook
  payload or signature. `access` and `refresh` are only in the answers of login and token refresh.
- The customer's order history does not say which admin changed the order. Only the admin API does.
- **Crashes:** the client gets 500 `SERVER_ERROR` and nothing else. The trace goes to the server log. In development, with `DEBUG` on, Django
  shows its own detailed page instead.
- No card details are ever received or stored. The customer would enter them at the payment provider.

## Production settings

In `config/settings/prod.py`. Every variable is in the table in `docs/deployment.md`. `test_security_settings.py` loads the real file.

- `DEBUG` is written in the file and is not read from the environment, so no variable can turn it on.
- The app does not start without real host names in `DJANGO_ALLOWED_HOSTS`.
- Plain HTTP is redirected to HTTPS, except `/health/`, which the host checks from inside.
- HSTS starts at one hour, because a mistake cannot be undone in the browsers that saw it.
- The cookies of Django admin are only sent over HTTPS.

`manage.py check --deploy` has two warnings left: HSTS for subdomains and the preload list. Both promise something about the whole domain.
On a host's shared domain that is not ours to promise.

## No CORS

There is no `django-cors-headers`. CORS is for a web page on one origin that calls an API on another. Here both have the same origin
(D33): the Vite proxy in development, and Nginx in production. Without CORS headers, browsers do not let other websites read our
responses, which is what we want. A frontend on another domain would need the package, with a list of allowed origins.

## API documentation

`/api/docs/` (Swagger) and `/api/redoc/` are public, so evaluators can read them without an account. They show which endpoints exist, but
give no access. Both load their JavaScript from the jsDelivr CDN with fixed versions, so they need an internet connection.
