import client from "./client";

export interface Enrollment {
  id: number;
  course: string;
  year: number;
  semester: number;
  academic_year: string;
  active: boolean;
}

export interface StudentProfile {
  id: number;
  name: string;
  email: string;
  created_at: string;
  enrollments: Enrollment[];
}

export async function getMe(): Promise<StudentProfile> {
  const { data } = await client.get<StudentProfile>("/students/me");
  return data;
}
