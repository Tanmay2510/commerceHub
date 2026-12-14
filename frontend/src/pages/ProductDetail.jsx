import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Button, Card, ErrorBox, Field, Loading, Notice } from "../components.jsx";
import { formatMoney } from "../format.js";
import { useAction, useFetch } from "../hooks.js";
import { ProductImage } from "./Products.jsx";

export default function ProductDetail() {
  const { id } = useParams();
  const { data: product, error } = useFetch(`/api/products/${id}/`);

  if (error) return <ErrorBox error={error} />;
  if (!product) return <Loading />;
  return (
    <Card>
      <div className="grid gap-6 md:grid-cols-2">
        <ProductImage product={product} className="h-72" />
        <div>
          <h1 className="text-xl font-semibold">{product.name}</h1>
          <p className="text-sm text-slate-500">
            {product.category.name} · {product.sku}
          </p>
          <p className="my-3 text-2xl font-semibold">{formatMoney(product.price)}</p>
          <p className="mb-4 text-sm whitespace-pre-line">{product.description}</p>
          <AddToCart product={product} />
        </div>
      </div>
    </Card>
  );
}

function AddToCart({ product }) {
  const { user, isAdmin } = useAuth();
  const { busy, error, run } = useAction();
  const [added, setAdded] = useState(false);
  const navigate = useNavigate();

  if (isAdmin) return null;
  if (product.available === 0) return <Notice>Out of stock.</Notice>;

  function submit(event) {
    event.preventDefault();
    if (!user) return navigate("/login", { state: { from: `/products/${product.id}` } });
    const quantity = Number(new FormData(event.currentTarget).get("quantity"));
    setAdded(false);
    run(async () => {
      await api.post("/api/cart/items/", { product_id: product.id, quantity });
      setAdded(true);
    });
  }

  return (
    <form onSubmit={submit}>
      <div className="flex items-end gap-3">
        <Field label="Quantity" name="quantity" type="number" min="1" defaultValue="1" required className="w-24" />
        <Button type="submit" disabled={busy}>
          Add to cart
        </Button>
      </div>
      <p className="mt-2 text-xs text-slate-500">{product.available} in stock</p>
      <ErrorBox error={error} />
      {added && (
        <p role="status" className="mt-3 text-sm text-green-700">
          Added.{" "}
          <Link to="/cart" className="underline">
            Go to cart
          </Link>
        </p>
      )}
    </form>
  );
}
