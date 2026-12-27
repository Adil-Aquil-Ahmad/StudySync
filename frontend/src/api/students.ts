import client from "./client";

export interface Enrollment {
  id: number;
  education_level: "school" | "university";
  /** set for school students (grades 6-12) */
  grade: number | null;
  /** set for university students */
  course: string | null;
  year: number | null;
  semester: number | null;
  academic_year: string;
  active: boolean;
  /** server-rendered description, e.g. "Class 6" or "B.Tech CSE - Year 2, Semester 4" */
  label: string;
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

/** Move to another class (school: grade) or year/semester (university). The old
 *  enrollment is kept, inactive, so earlier books and results stay with it. */
export async function changeClass(change: {
  grade?: number;
  year?: number;
  semester?: number;
  academic_year?: string;
}): Promise<StudentProfile> {
  const { data } = await client.post<StudentProfile>("/students/me/class", change);
  return data;
}
