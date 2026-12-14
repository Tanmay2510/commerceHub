import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "./api.js";

/** const { data, error, loading, reload, setData } = useFetch("/api/cart/"). The old data stays until the new arrives. */
export function useFetch(path) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let outdated = false; // Set when the path has changed, so a slow old answer cannot replace a newer one.
    setState((old) => ({ ...old, loading: true }));
    api.get(path).then(
      (data) => !outdated && setState({ data, error: null, loading: false }),
      (error) => !outdated && setState({ data: null, error, loading: false }),
    );
    return () => {
      outdated = true;
    };
  }, [path, version]);

  const reload = useCallback(() => setVersion((old) => old + 1), []);
  const setData = useCallback((data) => setState({ data, error: null, loading: false }), []);
  return { ...state, reload, setData };
}

/** const { busy, error, run } = useAction(). run(async () => ...) keeps track of one button or form. */
export function useAction() {
  const [state, setState] = useState({ busy: false, error: null });

  async function run(action) {
    setState({ busy: true, error: null });
    try {
      await action();
      setState({ busy: false, error: null });
    } catch (error) {
      setState({ busy: false, error });
    }
  }
  return { ...state, run };
}

/**
 * One key per attempt. Pressing the button again after an error sends the same key, so the server can recognise the
 * repeat. A different request, such as another address, is a new attempt and gets a new key (docs/idempotency.md).
 */
export function useIdempotencyKey() {
  const attempt = useRef({ request: null, key: null });

  return function keyFor(body) {
    const request = JSON.stringify(body);
    if (attempt.current.request !== request) attempt.current = { request, key: crypto.randomUUID() };
    return attempt.current.key;
  };
}
