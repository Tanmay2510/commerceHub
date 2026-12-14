import { useState } from "react";

import { api } from "../api.js";
import { Button, Card, ErrorBox, Field, Pagination, Table } from "../components.jsx";
import { toQuery } from "../format.js";
import { useAction, useFetch } from "../hooks.js";

export default function AdminProductImages() {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [openId, setOpenId] = useState(null); // The product whose upload form is open.
  const { data, error, reload } = useFetch(`/api/admin/products/${toQuery({ search, page })}`);

  function submitSearch(event) {
    event.preventDefault();
    setSearch(new FormData(event.currentTarget).get("search").trim());
    setPage(1);
  }

  function uploaded() {
    setOpenId(null);
    reload();
  }

  return (
    <Card title="Product images">
      <form onSubmit={submitSearch} className="mb-4 flex items-end gap-2">
        <Field label="Product name or SKU" name="search" type="search" />
        <Button type="submit">Search</Button>
      </form>
      <ErrorBox error={error} />

      {data && (
        <>
          <Table columns={["Product", "Images", ""]}>
            {data.results.map((product) => (
              <tr key={product.id}>
                <td>
                  {product.name}
                  <span className="block text-xs text-slate-500">
                    {product.sku}
                    {!product.is_active && " (deactivated)"}
                  </span>
                </td>
                <td>
                  <div className="flex flex-wrap gap-2">
                    {product.images.map((image) => (
                      <img
                        key={image.id}
                        src={image.image}
                        alt={image.alt_text || product.name}
                        className="h-14 w-14 rounded border border-slate-200 object-contain"
                      />
                    ))}
                    {product.images.length === 0 && <span className="text-slate-500">None</span>}
                  </div>
                </td>
                <td>
                  {openId === product.id ? (
                    <UploadForm product={product} onUploaded={uploaded} onClose={() => setOpenId(null)} />
                  ) : (
                    <Button kind="secondary" onClick={() => setOpenId(product.id)}>
                      Add image
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </Table>
          {data.count === 0 && <p className="text-sm">No products match.</p>}
          <Pagination data={data} page={page} onChange={setPage} />
        </>
      )}
    </Card>
  );
}

function UploadForm({ product, onUploaded, onClose }) {
  const { busy, error, run } = useAction();

  function submit(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget); // Contains the file itself.
    run(async () => {
      await api.post(`/api/admin/products/${product.id}/images/`, form);
      onUploaded();
    });
  }

  return (
    <form onSubmit={submit}>
      <div className="flex flex-wrap items-end gap-2">
        {/* `accept` only filters the file dialog. The API checks the real format and size (A43). */}
        <Field label="JPEG, PNG or WebP, up to 5 MB" name="image" type="file" accept=".jpg,.jpeg,.png,.webp" required />
        <Field label="Description (optional)" name="alt_text" maxLength="255" />
        <Field label="Position (0 is first)" name="position" type="number" min="0" defaultValue="0" required />
        <Button type="submit" disabled={busy}>
          {busy ? "Uploading…" : "Upload"}
        </Button>
        <Button kind="secondary" onClick={onClose}>
          Close
        </Button>
      </div>
      <ErrorBox error={error} />
    </form>
  );
}
