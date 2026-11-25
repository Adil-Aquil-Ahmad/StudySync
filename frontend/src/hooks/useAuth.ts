import { useNavigate } from "react-router-dom";
import { parentGateApplies, requireParentCode } from "../lib/parentGate";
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

  /**
   * Signing out clears the lock along with everything else, so in the desktop shell
   * it needs the parent code - otherwise logging out is a one-click way around the
   * study requirement. In a plain browser there is no lock to evade, so it proceeds.
   */
  return async () => {
    if (parentGateApplies()) {
      const approved = await requireParentCode("logout");
      if (!approved) return;
    }
    clearTokens();
    navigate("/login");
  };
}
