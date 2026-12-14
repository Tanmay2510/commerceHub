import { Link, useSearchParams } from "react-router";

import { Button, ErrorBox, Field, Loading, Notice, Pagination, Select } from "../components.jsx";
import { formatMoney, toQuery } from "../format.js";
import { useFetch } from "../hooks.js";

/** The search, filter, order and page live in the URL, so the back button and shared links work. */
export default function Products() {
  const [params, setParams] = useSearchParams();
  const search = params.get("search") ?? "";
  const category = params.get("category") ?? "";
  const ordering = params.get("ordering") ?? "";
  const page = Number(params.get("page")) || 1;

  const categories = useFetch("/api/categories/");
  const products = useFetch(`/api/products/${toQuery({ search, category, ordering, page })}`);

  /** Any change except turning the page goes back to page 1. */
  const change = (changes) => setParams(toQuery({ search, category, ordering, ...changes }));

  function submitSearch(event) {
    event.preventDefault();
    change({ search: new FormData(event.currentTarget).get("search").trim() });
  }

  return (
    <>
      <div className="mb-4 flex flex-wrap items-end gap-3">
        {/* The key resets the text box when the search changes through the URL. */}
        <form key={search} onSubmit={submitSearch} className="flex items-end gap-2">
          <Field label="Search" name="search" type="search" defaultValue={search} />
          <Button type="submit">Search</Button>
        </form>
        <Select label="Category" value={category} onChange={(event) => change({ category: event.target.value })}>
          <option value="">All categories</option>
          {categories.data?.map((parent) => (
            <optgroup key={parent.id} label={parent.name}>
              <option value={parent.id}>All {parent.name}</option>
              {parent.children.map((child) => (
                <option key={child.id} value={child.id}>
                  {child.name}
                </option>
              ))}
            </optgroup>
          ))}
        </Select>
        <Select label="Sort by" value={ordering} onChange={(event) => change({ ordering: event.target.value })}>
          <option value="">Newest</option>
          <option value="price">Price: low to high</option>
          <option value="-price">Price: high to low</option>
          <option value="name">Name</option>
        </Select>
      </div>

      <ErrorBox error={products.error} />
      {!products.data && products.loading && <Loading />}
      {products.data?.count === 0 && <Notice>No products match.</Notice>}
      {products.data && (
        <>
          <ul className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
            {products.data.results.map((product) => (
              <ProductCard key={product.id} product={product} />
            ))}
          </ul>
          <Pagination data={products.data} page={page} onChange={(next) => change({ page: next })} />
        </>
      )}
    </>
  );
}

function ProductCard({ product }) {
  return (
    <li>
      <Link
        to={`/products/${product.id}`}
        className="block h-full rounded-lg border border-slate-200 bg-white p-3 hover:border-indigo-400"
      >
        <ProductImage product={product} className="mb-2 h-32" />
        <p className="text-sm font-medium">{product.name}</p>
        <p className="text-xs text-slate-500">{product.category.name}</p>
        <p className="mt-1 font-semibold">{formatMoney(product.price)}</p>
        {product.available === 0 && <p className="text-xs text-red-700">Out of stock</p>}
      </Link>
    </li>
  );
}

export function ProductImage({ product, className }) {
  const image = product.images[0];
  if (!image) {
    return (
      <div className={`flex items-center justify-center rounded bg-slate-100 text-xs text-slate-500 ${className}`}>
        No image
      </div>
    );
  }
  const alt = image.alt_text || product.name;
  return <img src={image.image} alt={alt} className={`w-full rounded object-contain ${className}`} />;
}
