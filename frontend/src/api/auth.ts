import client from "./client";

export type EducationLevel = "school" | "university";

export interface SignupPayload {
  name: string;
  email: string;
  password: string;
  academic_year: string;
  education_level: EducationLevel;
  /** school students (grades 6-12) */
  grade?: number | null;
  /** university students */
  course?: string | null;
  year?: number | null;
  semester?: number | null;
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
