import { useNavigate } from "react-router-dom";
import type { TokenResponse } from "../api/auth";

export function storeTokens(tokens: TokenResponse) {
  localStorage.setItem("access_token", tokens.access_token);
  localStorage.setItem("refresh_token", tokens.refresh_token);
}

export function clearTokens() {
  localStorage.removeItem("access_token");
  localStorage.removeItem("refresh_token");
}

export function isAuthenticated(): boolean {
  return Boolean(localStorage.getItem("access_token"));
}

export function useLogout() {
  const navigate = useNavigate();
  return () => {
    clearTokens();
    navigate("/login");
  };
}
