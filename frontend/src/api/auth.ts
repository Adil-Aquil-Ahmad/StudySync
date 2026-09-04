import client from "./client";

export interface SignupPayload {
  name: string;
  email: string;
  password: string;
  course: string;
  year: number;
  semester: number;
  academic_year: string;
}

export interface LoginPayload {
  email: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export async function signup(payload: SignupPayload): Promise<TokenResponse> {
  const { data } = await client.post<TokenResponse>("/auth/signup", payload);
  return data;
}

export async function login(payload: LoginPayload): Promise<TokenResponse> {
  const { data } = await client.post<TokenResponse>("/auth/login", payload);
  return data;
}
