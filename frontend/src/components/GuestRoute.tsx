import { Navigate, Outlet } from "react-router-dom";
import { isAuthenticated } from "../hooks/useAuth";

/**
 * Sign-in and sign-up pages are for signed-out visitors only.
 *
 * A signed-in student who reaches them (a link, the guided tour, typing the address)
 * goes back to the dashboard. Otherwise the sign-up page was a way to switch accounts
 * without logging out, and logging out on the desktop needs the parent's code.
 */
export default function GuestRoute() {
  return isAuthenticated() ? <Navigate to="/dashboard" replace /> : <Outlet />;
}
