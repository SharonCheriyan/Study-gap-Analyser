export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

export interface AuthUser {
  id: string;
  email: string;
  is_active: boolean;
  created_at: string;
}

export interface StudentProfile {
  id: string;
  user_id: string;
  email: string;
  full_name: string;
  university: string | null;
  degree_program: string | null;
  semester_or_year: string | null;
  study_preferences: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface RegisterPayload {
  email: string;
  password: string;
  full_name: string;
  university?: string;
  degree_program?: string;
  semester_or_year?: string;
}

export interface ProfileUpdatePayload {
  full_name?: string;
  university?: string | null;
  degree_program?: string | null;
  semester_or_year?: string | null;
  study_preferences?: Record<string, unknown>;
}
