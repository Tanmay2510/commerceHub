import { Link, NavLink, Route, Routes } from "react-router";

import { AdminOnly, CustomerOnly, useAuth } from "./auth.jsx";
import { Button, Notice } from "./components.jsx";
import AdminPayments from "./pages/AdminPayments.jsx";
import AdminProductImages from "./pages/AdminProductImages.jsx";
import AdminUsers from "./pages/AdminUsers.jsx";
import Cart from "./pages/Cart.jsx";
import Checkout from "./pages/Checkout.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Login from "./pages/Login.jsx";
import OrderDetail from "./pages/OrderDetail.jsx";
import Orders from "./pages/Orders.jsx";
import Payment from "./pages/Payment.jsx";
import ProductDetail from "./pages/ProductDetail.jsx";
import Products from "./pages/Products.jsx";
import Register from "./pages/Register.jsx";

const customer = (page) => <CustomerOnly>{page}</CustomerOnly>;
const admin = (page) => <AdminOnly>{page}</AdminOnly>;

export default function App() {
  return (
    <>
      <Header />
      <main className="mx-auto max-w-6xl p-4">
        <Routes>
          <Route path="/" element={<Products />} />
          <Route path="/products/:id" element={<ProductDetail />} />
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route path="/cart" element={customer(<Cart />)} />
          <Route path="/checkout" element={customer(<Checkout />)} />
          <Route path="/orders" element={customer(<Orders />)} />
          <Route path="/orders/:id" element={customer(<OrderDetail />)} />
          <Route path="/orders/:id/pay" element={customer(<Payment />)} />
          <Route path="/dashboard" element={admin(<Dashboard />)} />
          <Route path="/dashboard/payments" element={admin(<AdminPayments />)} />
          <Route path="/dashboard/users" element={admin(<AdminUsers />)} />
          <Route path="/dashboard/images" element={admin(<AdminProductImages />)} />
          <Route path="*" element={<Notice>This page does not exist.</Notice>} />
        </Routes>
      </main>
    </>
  );
}

function Header() {
  const { user, isAdmin, logout } = useAuth();
  const link = ({ isActive }) => (isActive ? "font-semibold text-indigo-700" : "hover:text-indigo-700");

  return (
    <header className="border-b border-slate-200 bg-white">
      <nav className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-5 gap-y-2 p-4 text-sm">
        <Link to="/" className="text-lg font-bold text-indigo-700">
          CommerceHub
        </Link>
        <NavLink to="/" className={link} end>
          Products
        </NavLink>
        {user && !isAdmin && (
          <>
            <NavLink to="/cart" className={link}>
              Cart
            </NavLink>
            <NavLink to="/orders" className={link}>
              My orders
            </NavLink>
          </>
        )}
        {isAdmin && (
          <>
            <NavLink to="/dashboard" className={link} end>
              Dashboard
            </NavLink>
            <NavLink to="/dashboard/payments" className={link}>
              Payments
            </NavLink>
            <NavLink to="/dashboard/users" className={link}>
              Users
            </NavLink>
            <NavLink to="/dashboard/images" className={link}>
              Product images
            </NavLink>
          </>
        )}
        <div className="ml-auto flex items-center gap-4">
          {user ? (
            <>
              <span className="text-slate-500">{user.email}</span>
              <Button kind="secondary" onClick={logout}>
                Log out
              </Button>
            </>
          ) : (
            <>
              <NavLink to="/login" className={link}>
                Log in
              </NavLink>
              <NavLink to="/register" className={link}>
                Register
              </NavLink>
            </>
          )}
        </div>
      </nav>
    </header>
  );
}
